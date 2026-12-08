"""OMA medicine data: BPOM register snapshot, plain-language cards and DDInter interactions, keyed by NIE.

Source: the OMA-datasets package (data/oma/oma_master.sqlite.zip, unzipped on first use). Read-only.

Safety rules, enforced here and not in the UI:
- An unknown NIE returns None / a not-found card. Nothing is guessed.
- A missing explanation returns only what is known (ingredients without one are listed as such).
- An empty interaction result means "no data", never "safe".
- Registration (expiry) status is returned as data: izin_berlaku, masa_berlaku, status_izin. It is worked out at
  query time from masa_berlaku and today's date (the stored status column is ignored); no date -> unknown, never valid.
- No doses: the dosage section is always empty and dose-like text is never added.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import sqlite3
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from core.exceptions import OMAError
from services.oma_kb.kb_penjelasan import ALIASES, KB, lookup
from services.oma_kb.oma_explain import Explainer, combination_rules

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "oma"
DB_NAME = "oma_master.sqlite"
ZIP_NAME = "oma_master.sqlite.zip"
YOLO_MAP = ROOT / "data" / "vision_yolo_class_to_bpom_nie.csv"
PROMPT_PATH = Path(__file__).resolve().parent / "oma_kb" / "prompt_penjelasan_ai.md"
_SNAPSHOT_RE = re.compile(r"snapshot (\d{4}-\d{2}-\d{2})")  # read from the register's own `source` column


def source_line(snapshot_date: str | None) -> str:
    """The record's Source line, with the snapshot date taken from the data."""
    snap = f"BPOM register snapshot dated {snapshot_date}" if snapshot_date else "BPOM register snapshot (date unknown)"
    return (f"{snap} (third-party copy; check cekbpom.pom.go.id) · "
            "explanations: OMA draft, pending pharmacist review · interactions: DDInter 2.0 (CC BY-NC-SA 4.0)")


DDI_SOURCE = "DDInter 2.0, CC BY-NC-SA 4.0"
VISIBLE_PAIRS = 15  # interaction partners listed in the record text; the full list stays in interaction_data


class MedicineDataUnavailable(OMAError):
    """The OMA-datasets database is missing or cannot be opened."""


STATUS_LABEL = {"valid": "Berlaku", "expired": "Kedaluwarsa", "unknown": "Tidak diketahui"}
UNKNOWN_STATUS_TEXT = ("Tanggal berlaku izin edar tidak ada di data. "
                       "Cek di cekbpom.pom.go.id sebelum membeli.")


def _today() -> date:
    return date.today()


def registration_status(masa_berlaku: object, today: date | None = None) -> str:
    """Worked out at query time, never stored: 'valid' if the registration runs to `today` or later,
    'expired' if it ended before `today`, 'unknown' when there is no readable date (never 'valid')."""
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", str(masa_berlaku or ""))
    if not m:
        return "unknown"
    try:
        until = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return "unknown"
    return "valid" if until >= (today or _today()) else "expired"


class _StatusExplainer(Explainer):
    """Explainer whose product row carries status_izin worked out from masa_berlaku and `today`
    (the stored column is ignored). oma_explain.py itself is unchanged."""
    today: date | None = None

    def product(self, nie):
        row = super().product(nie)
        if row is None:
            return None
        p = dict(row)
        p["status_izin"] = STATUS_LABEL[registration_status(p.get("masa_berlaku"), self.today)]
        return p


def normalize_nie(value: object) -> str:
    """BPOM registration number key: uppercase, letters and digits only ('dtl 1111-641504 a1' -> 'DTL1111641504A1')."""
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


_unzip_lock = threading.Lock()


def ensure_database(data_dir: Path = DATA_DIR) -> Path:
    """Path of the SQLite file, unzipping it from the package zip on first use (only the expected member)."""
    db = data_dir / DB_NAME
    with _unzip_lock:
        if db.is_file():
            return db
        z = data_dir / ZIP_NAME
        if not z.is_file():
            raise MedicineDataUnavailable(f"{DB_NAME} / {ZIP_NAME} not found in {data_dir}")
        with zipfile.ZipFile(z) as zf:
            member = next((n for n in zf.namelist() if Path(n).name == DB_NAME), None)
            if member is None:
                raise MedicineDataUnavailable(f"{ZIP_NAME} does not contain {DB_NAME}")
            part = db.with_name(DB_NAME + ".part")
            with zf.open(member) as src, open(part, "wb") as dst:  # written by name, never by archive path
                shutil.copyfileobj(src, dst)
            part.replace(db)
    return db


@dataclass(frozen=True)
class ProductSummary:
    nie: str
    name: str
    composition: str   # "PARACETAMOL, CAFFEINE" as registered; '' when BPOM lists none
    golongan: str      # Obat bebas / Obat bebas terbatas / Obat keras / ...
    status_izin: str   # Berlaku / Kedaluwarsa / Tidak diketahui, worked out from masa_berlaku at query time
    pendaftar: str = ""  # registrant / manufacturer as registered
    masa_berlaku: str = ""  # registration valid until (YYYY-MM-DD) as in the snapshot; '' when not in the data


@dataclass
class InteractionResult:
    """DDInter pairs for a product's ingredients. has_data False means NO DATA, never 'no interaction' or 'safe'."""
    by_ingredient: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # ingredient -> level -> partners
    other_count: int = 0                     # Minor + Unknown pairs (counted, not listed)
    unmapped: list[str] = field(default_factory=list)  # ingredients with no DDInter id: no data for them
    combination_warnings: list[str] = field(default_factory=list)

    @property
    def has_data(self) -> bool:
        return bool(self.by_ingredient) or self.other_count > 0

    def count(self, level: str) -> int:
        return sum(len(v.get(level, [])) for v in self.by_ingredient.values())


def _summary(r, today: date | None = None) -> ProductSummary:
    comp = ", ".join(p.strip() for p in (r["komposisi"] or "").split("|") if p.strip())
    status = STATUS_LABEL[registration_status(r["masa_berlaku"], today)]
    until = str(r["masa_berlaku"] or "")[:10] if status != STATUS_LABEL["unknown"] else ""
    return ProductSummary(r["nie"], r["nama_produk"] or "", comp, r["golongan"] or "", status,
                          (r["pendaftar"] or "").strip(), until)


_VALID_FIRST = "CASE WHEN substr(coalesce(masa_berlaku,''),1,10) >= :today THEN 0 ELSE 1 END"


def _like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class MedicineData:
    """Read-only access to the OMA master database. One instance is shared by the app (thread-safe via a lock)."""

    def __init__(self, sqlite_path: Path | str):
        path = Path(sqlite_path)
        if not path.is_file():
            raise MedicineDataUnavailable(f"{path} not found")
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        self.db = conn
        self._explainer = _StatusExplainer.__new__(_StatusExplainer)  # reuse its logic on our read-only connection
        self._explainer.db = conn
        self._lock = threading.Lock()
        self._yolo: dict[str, list[str]] | None = None
        self._snapshot: str | None = None

    @classmethod
    def open_default(cls) -> "MedicineData":
        return cls(ensure_database())

    def _q(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, params).fetchall()

    def snapshot_date(self) -> str | None:
        """Snapshot date (YYYY-MM-DD) stated in the register's source column; the oldest if several; None if absent."""
        if self._snapshot is None:
            rows = self._q("SELECT DISTINCT source FROM id_bpom_obat_terdaftar")
            dates = sorted(m.group(1) for r in rows if (m := _SNAPSHOT_RE.search(r[0] or "")))
            self._snapshot = dates[0] if dates else ""
        return self._snapshot or None

    @property
    def source(self) -> str:
        return source_line(self.snapshot_date())

    # ---- products
    def count(self) -> int:
        return int(self._q("SELECT count(*) FROM id_bpom_obat_terdaftar")[0][0])

    def product(self, nie: str) -> ProductSummary | None:
        rows = self._q("SELECT * FROM id_bpom_obat_terdaftar WHERE nie=?", (normalize_nie(nie),))
        return _summary(rows[0]) if rows else None

    def search(self, query: str, limit: int = 25) -> list[ProductSummary]:
        """Product name or registered composition contains the query. Prefix name matches first, valid before expired."""
        q = (query or "").strip().lower()
        if len(q) < 2:
            return []
        esc = _like_escape(q)
        rows = self._q(
            "SELECT * FROM id_bpom_obat_terdaftar WHERE trim(coalesce(nama_produk,'')) <> '' "
            "AND (lower(nama_produk) LIKE :any ESCAPE '\\' OR lower(coalesce(komposisi,'')) LIKE :any ESCAPE '\\') "
            "ORDER BY CASE WHEN lower(nama_produk) LIKE :pre ESCAPE '\\' THEN 0 ELSE 1 END, "
            f"{_VALID_FIRST}, length(nama_produk), nama_produk LIMIT :lim",
            {"any": f"%{esc}%", "pre": f"{esc}%", "lim": int(limit), "today": _today().isoformat()})
        return [_summary(r) for r in rows]

    def by_exact_names(self, names: list[str], per_name: int = 3) -> list[ProductSummary]:
        """Products whose registered name equals one of `names` (case-insensitive). Candidates only."""
        toks = sorted({n.strip().lower() for n in names if 3 <= len(n.strip()) <= 60})[:40]
        if not toks:
            return []
        params = {f"t{i}": t for i, t in enumerate(toks)}
        rows = self._q(
            f"SELECT * FROM id_bpom_obat_terdaftar WHERE lower(nama_produk) IN ({','.join(':' + k for k in params)}) "
            f"ORDER BY {_VALID_FIRST}, nama_produk LIMIT :lim",
            {**params, "today": _today().isoformat(), "lim": per_name * len(toks)})
        return [_summary(r) for r in rows]

    def yolo_candidates(self, yolo_label: str) -> list[ProductSummary]:
        """Candidate products for a detector class (data/vision_yolo_class_to_bpom_nie.csv). A hint, never an identification."""
        if self._yolo is None:
            mapping: dict[str, list[str]] = {}
            if YOLO_MAP.is_file():
                with YOLO_MAP.open(encoding="utf-8", newline="") as f:
                    for row in csv.DictReader(f):
                        mapping.setdefault(row["yolo_class"], []).append(normalize_nie(row["nie"]))
            self._yolo = mapping
        found = [p for p in (self.product(n) for n in self._yolo.get(yolo_label, [])) if p]
        return sorted(found, key=lambda p: (p.status_izin != "Berlaku", p.name))

    # ---- explanation card
    def explain(self, nie: str, today: date | None = None) -> dict:
        """Explainer.explain() on the read-only database. Unknown NIE -> {'ditemukan': False, ...}.
        Registration status is worked out from masa_berlaku and `today` (default: the real date)."""
        with self._lock:
            self._explainer.today = today or _today()
            card = self._explainer.explain(normalize_nie(nie))
        if card.get("ditemukan") and registration_status(self._masa_berlaku(card["nie"]), today) == "unknown":
            card["izin_berlaku"] = None  # unknown is never valid
            card["status_bpom"] = UNKNOWN_STATUS_TEXT
        return card

    @staticmethod
    def to_text(card: dict) -> str:
        return Explainer.to_text(card)

    def _ingredients(self, nie: str) -> list[sqlite3.Row]:
        return self._q(
            "SELECT i.bahan_aktif_norm, i.bahan_aktif_asli, x.ddinter_id, x.nama_internasional_usan "
            "FROM id_bpom_obat_bahan_aktif i LEFT JOIN ref_ingredient_crosswalk x "
            "ON x.bahan_aktif_norm = i.bahan_aktif_norm WHERE i.nie=? ORDER BY i.urutan", (normalize_nie(nie),))

    # ---- interactions
    def interactions(self, nie: str) -> InteractionResult:
        """DDInter pairs for the product's ingredients (via ref_ingredient_crosswalk) + combination_rules().
        Major and Moderate partners are listed per ingredient; Minor and Unknown are counted."""
        res = InteractionResult()
        rows = self._ingredients(nie)
        tags = [e["t"] for _, e in (lookup(r["bahan_aktif_norm"]) for r in rows) if e]
        res.combination_warnings = combination_rules(tags, [r["bahan_aktif_norm"] for r in rows])
        ids: dict[str, str] = {}
        for r in rows:
            name = (r["bahan_aktif_norm"] or r["bahan_aktif_asli"] or "").title()
            if r["ddinter_id"]:
                ids[r["ddinter_id"]] = name
            elif name and name not in res.unmapped:
                res.unmapped.append(name)
        if not ids:
            return res
        marks = ",".join("?" * len(ids))
        pairs = self._q(f"SELECT DDInterID_A, Drug_A, DDInterID_B, Drug_B, Level FROM safety_ddi_pairs_ddinter "
                        f"WHERE DDInterID_A IN ({marks}) OR DDInterID_B IN ({marks})", (*ids, *ids))
        for p in pairs:
            for own, partner in ((p["DDInterID_A"], p["Drug_B"]), (p["DDInterID_B"], p["Drug_A"])):
                if own not in ids:
                    continue
                if p["Level"] in ("Major", "Moderate"):
                    lst = res.by_ingredient.setdefault(ids[own], {}).setdefault(p["Level"], [])
                    if partner not in lst:
                        lst.append(partner)
                else:
                    res.other_count += 1
        for levels in res.by_ingredient.values():
            for lst in levels.values():
                lst.sort(key=str.lower)
        return res

    # ---- record for the existing Database page
    def record(self, nie: str, today: date | None = None) -> dict | None:
        """Card + interactions mapped onto the record keys the Database page already renders.
        None when the NIE is unknown (the page's existing 'Record not found' path)."""
        card = self.explain(nie, today)
        if not card.get("ditemukan"):
            return None
        p = self.product(card["nie"])
        inter = self.interactions(card["nie"])
        snap = self.snapshot_date()
        status = (f"Status BPOM menurut snapshot data {snap or '(tanggal tidak diketahui)'} (bukan data langsung): "
                  f"{card['status_bpom']}")
        uses = ([card["ringkasan"], ""] if card.get("ringkasan") else [])
        uses += [f"- {i['bahan']} ({i['golongan_bahan']}): {i['untuk_apa']} {i['cara_kerja']}" for i in card["isi"]]
        uses += [f"- {k['bahan']}: " + (k["kelompok"] + ". " if k.get("kelompok") else "")
                 + "Penjelasan sederhana belum tersedia." for k in card["belum_ada_penjelasan"]]
        if card.get("pesan_belum_lengkap"):
            uses += ["", card["pesan_belum_lengkap"]]
        before = [status]
        if card.get("arti_golongan"):
            before.append(f"{card['golongan']}: {card['arti_golongan']}")
        before += [f"- {x}" for x in card["hati_hati"] if x not in inter.combination_warnings]
        warnings = ([card["status_bpom"]] if not card["izin_berlaku"] else [])
        warnings += [f"- {x}" for x in card["segera_ke_dokter"]]
        return {
            # keys the page reads
            "id": card["nie"], "name": card["nama"], "generic_name": p.composition if p else "",
            "drug_class": card.get("golongan") or "", "source": self.source, "url": "",
            "uses": "\n".join(uses).strip(),
            "warnings": "\n".join(warnings).strip(),
            "before_taking": "\n".join(before).strip(),
            "dosage": "",  # never: OMA returns no doses
            "side_effects": "\n".join(f"- {x}" for x in card["reaksi_umum"]),
            "interactions": interactions_text(inter),
            # data with no UI field yet (kept for the report / later use)
            "nie": card["nie"],
            "status_izin": STATUS_LABEL[registration_status(self._masa_berlaku(card["nie"]), today)],
            "izin_berlaku": card["izin_berlaku"], "masa_berlaku": self._masa_berlaku(card["nie"]),
            "snapshot_date": snap, "bentuk": card.get("bentuk"), "kemasan": card.get("kemasan"),
            "pendaftar": card.get("pendaftar"), "warna_golongan": card.get("warna_golongan"),
            "lengkap": card.get("lengkap"), "catatan": card.get("catatan"), "card": card,
            "interaction_data": inter,
        }

    def _masa_berlaku(self, nie: str) -> str:
        rows = self._q("SELECT masa_berlaku FROM id_bpom_obat_terdaftar WHERE nie=?", (normalize_nie(nie),))
        return (rows[0][0] or "")[:10] if rows else ""


def interactions_text(inter: InteractionResult) -> str:
    """Plain text for the record's Interactions section. Empty data reads as 'no data', never as safe."""
    lines: list[str] = []
    if inter.combination_warnings:
        lines += ["Kombinasi bahan dalam produk ini:"] + [f"- {w}" for w in inter.combination_warnings] + [""]
    if inter.has_data:
        lines.append(f"Interaksi dengan obat lain ({DDI_SOURCE}):")
        # Major first, then Moderate; within a level, ingredients take turns so none is crowded out.
        budget, hidden = VISIBLE_PAIRS, 0
        for level in ("Major", "Moderate"):
            pools = {ing: lv.get(level) or [] for ing, lv in inter.by_ingredient.items()}
            taken = dict.fromkeys(pools, 0)
            while budget and any(taken[i] < len(p) for i, p in pools.items()):
                for ing, partners in pools.items():
                    if budget and taken[ing] < len(partners):
                        taken[ing] += 1
                        budget -= 1
            for ing, partners in pools.items():
                hidden += len(partners) - taken[ing]
                if taken[ing]:
                    lines.append(f"- {ing}, {level} ({len(partners)}): " + ", ".join(partners[:taken[ing]]) + ".")
        if hidden:
            lines.append(f"- dan {hidden} pasangan Major/Moderate lainnya.")
        if inter.other_count:
            lines.append(f"- {inter.other_count} pasangan lain (Minor atau tingkat tidak diketahui) tidak ditampilkan.")
    else:
        lines.append("Tidak ada data interaksi di DDInter untuk bahan produk ini. Artinya tidak ada data, "
                     "bukan berarti aman.")
    if inter.unmapped:
        lines.append("Tidak ada data DDInter untuk: " + ", ".join(inter.unmapped)
                     + ". Artinya tidak ada data, bukan berarti aman.")
    lines.append("Data DDInter tidak lengkap: beberapa golongan obat tidak tercakup. Tanyakan apoteker.")
    return "\n".join(lines).strip()


# ---- optional AI rephrasing guard (not connected to any LLM; prompt_penjelasan_ai.md)
_DOSE_NUM = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|ml|tablet|kaplet|kapsul|kali)\b", re.I)


def ai_system_prompt() -> str:
    """The system prompt block from prompt_penjelasan_ai.md."""
    text = PROMPT_PATH.read_text(encoding="utf-8")
    m = re.search(r"## System prompt\s*```\s*\n(.*?)```", text, re.S)
    return m.group(1).strip() if m else ""


def ai_user_message(card: dict, question: str = "") -> str:
    return f"<kartu>{json.dumps(card, ensure_ascii=False)}</kartu>\nPertanyaan pengguna: {question or 'Jelaskan obat ini.'}"


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s.lower().replace(",", "."))


def check_rephrase(text: str, card: dict) -> list[str]:
    """Post-checks from prompt_penjelasan_ai.md. Empty list = passed.
    1. Every known ingredient named in the answer must be in the card (isi or belum_ada_penjelasan).
    2. No number with mg/ml/tablet/kali unless it appears in the card."""
    problems: list[str] = []
    low = (text or "").lower()
    named = [i["bahan"].lower() for i in card.get("isi", [])] + [k["bahan"].lower()
                                                                  for k in card.get("belum_ada_penjelasan", [])]
    allowed = set(named) | {ALIASES.get(n, n) for n in named}
    for name in set(KB) | set(ALIASES):
        if re.search(rf"\b{re.escape(name)}\b", low) and ALIASES.get(name, name) not in allowed and name not in allowed:
            problems.append(f"bahan tidak ada di kartu: {name}")
    card_text = _norm(json.dumps(card, ensure_ascii=False))
    for m in _DOSE_NUM.findall(text or ""):
        if _norm(m) not in card_text:
            problems.append(f"angka/dosis tidak ada di kartu: {m}")
    return problems


def safe_rephrase(card: dict, ai_text: str | None) -> str:
    """Use the AI text only if it passes every post-check; otherwise Explainer.to_text(card)."""
    if not card.get("ditemukan") or not ai_text or not ai_text.strip() or check_rephrase(ai_text, card):
        return Explainer.to_text(card)
    return ai_text.strip()
