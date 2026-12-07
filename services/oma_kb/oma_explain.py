"""
OMA explanation layer: NIE (from photo/OCR) -> one simple, accurate card in Bahasa Indonesia.

    from oma_explain import Explainer
    ex = Explainer("oma_master.sqlite")
    card = ex.explain("DTL0323406237A1")      # dict, ready for the UI or as facts for the AI
    print(ex.to_text(card))                     # plain text version

Rules the card follows
  * Every sentence comes from the reviewed knowledge base (kb_penjelasan.py) or the BPOM row. Nothing is generated.
  * Combination products are explained per ingredient, then side effects and warnings are merged without repeats.
  * Combination rules add the warnings that only appear when ingredients meet (two sedatives, decongestant + caffeine...).
  * An ingredient without an entry is listed under `belum_ada_penjelasan`; the card never guesses.
"""
import re, sqlite3
from datetime import date
try:  # OMA: vendored as the package services.oma_kb (only change to this file)
    from .kb_penjelasan import KB, lookup
except ImportError:
    from kb_penjelasan import KB, lookup

GOLONGAN_INFO = {
    "Obat bebas": ("hijau", "Boleh dibeli tanpa resep. Ikuti aturan pakai di kemasan."),
    "Obat bebas terbatas": ("biru", "Boleh dibeli tanpa resep, tapi ada batas dosis. Baca peringatan di kemasan."),
    "Obat keras": ("merah", "Harus dengan resep dokter. Gunakan sesuai petunjuk dokter atau apoteker."),
    "Psikotropika": ("merah", "Obat keras khusus. Hanya dengan resep dan pengawasan dokter."),
    "Narkotika": ("merah", "Obat narkotika. Hanya dengan resep dan pengawasan dokter."),
    "EUA": ("abu", "Izin penggunaan darurat. Hanya di fasilitas kesehatan."),
}
ATC1 = {"A": "saluran cerna dan metabolisme", "B": "darah", "C": "jantung dan pembuluh darah", "D": "kulit",
        "G": "saluran kemih dan hormon reproduksi", "H": "hormon", "J": "infeksi (antibiotik, antivirus, vaksin)",
        "L": "kanker dan sistem imun", "M": "otot, sendi, dan tulang", "N": "otak dan saraf", "P": "parasit (cacing, malaria)",
        "R": "saluran napas", "S": "mata dan telinga", "V": "lain-lain"}
HELPER_TAGS = {"kafein"}   # bahan pendukung: tidak masuk kalimat ringkasan utama

ALERGI = "Gatal-gatal, bengkak di wajah atau bibir, atau sesak napas (tanda alergi obat)"
PENUTUP = "Informasi umum, bukan pengganti saran dokter atau apoteker. Ikuti aturan pakai di kemasan."
BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]

def _tgl(s):
    if not s or str(s) == "nan": return None
    y, m, d = str(s)[:10].split("-")
    return f"{int(d)} {BULAN[int(m) - 1]} {y}"

def _uniq(items, limit=None):
    out, seen = [], set()
    for x in items:
        key = re.sub(r"\W+", "", x.lower())
        if key and key not in seen:
            seen.add(key); out.append(x)
    return out[:limit] if limit else out

def combination_rules(tags, names):
    """Warnings that come from the mix, not from one ingredient."""
    w = []
    n_sed = sum(t.count("sedatif") for t in tags)
    if "paracetamol" in sum(tags, []):
        w.append("Jangan diminum bersama obat lain yang juga berisi paracetamol (banyak obat flu dan pereda nyeri berisi paracetamol).")
    if n_sed >= 2:
        w.append("Berisi lebih dari satu bahan yang membuat mengantuk: efek kantuknya bisa lebih kuat.")
    if any("sedatif" in t for t in tags):
        w.append("Jangan diminum bersama alkohol, obat tidur, atau obat penenang.")
    if any("dekongestan" in t for t in tags):
        w.append("Penderita darah tinggi atau penyakit jantung sebaiknya tanya dokter dulu.")
    if sum("dekongestan" in t for t in tags) >= 2:
        w.append("Berisi dua pelega hidung sekaligus: jangan ditambah obat flu lain.")
    if any("dekongestan" in t for t in tags) and any("kafein" in t for t in tags):
        w.append("Pelega hidung + kafein dapat membuat jantung berdebar; hindari kopi tambahan.")
    if any("nsaid" in t for t in tags):
        w.append("Bila curiga demam berdarah (DBD), jangan pakai obat ini; gunakan paracetamol dan periksa ke dokter.")
        w.append("Jangan digabung dengan obat antiradang lain atau obat pengencer darah.")
    if any("serotonergik" in t for t in tags):
        w.append("Jangan diminum bila sedang memakai obat antidepresan, kecuali atas saran dokter.")
    if any("antibiotik" in t for t in tags):
        w.append("Habiskan sesuai resep walau sudah merasa sehat; jangan dibagi ke orang lain.")
    return w

class Explainer:
    def __init__(self, sqlite_path):
        self.db = sqlite3.connect(sqlite_path)
        self.db.row_factory = sqlite3.Row

    def product(self, nie):
        nie = re.sub(r"[^A-Z0-9]", "", nie.upper())
        return self.db.execute("SELECT * FROM id_bpom_obat_terdaftar WHERE nie=?", (nie,)).fetchone()

    def ingredients(self, nie):
        return self.db.execute("SELECT * FROM id_bpom_obat_bahan_aktif WHERE nie=? ORDER BY urutan", (nie,)).fetchall()

    def explain(self, nie):
        p = self.product(nie)
        if p is None:
            return {"ditemukan": False, "nie": nie,
                    "pesan": "Nomor izin edar ini tidak ditemukan di data BPOM OMA. Cek ulang di cekbpom.pom.go.id; "
                             "bila tetap tidak ada, jangan gunakan obat ini."}
        warna, arti = GOLONGAN_INFO.get(p["golongan"], ("abu", ""))
        berlaku = p["status_izin"] == "Berlaku"
        isi, tags, reaksi, bahaya, hati, kosong, s_list = [], [], [], [], [], [], []
        for row in self.ingredients(p["nie"]):
            key, e = lookup(row["bahan_aktif_norm"])
            nama_tampil = (row["bahan_aktif_norm"] or row["bahan_aktif_asli"]).title()
            if not e:
                atc = (row["atc_code"] or "").split("|")[0] if "atc_code" in row.keys() else ""
                grup = ATC1.get(atc[:1]) if atc else None
                kosong.append({"bahan": nama_tampil, "atc": atc or None,
                               "kelompok": f"Termasuk obat untuk {grup}" if grup else None})
                continue
            isi.append({"bahan": nama_tampil, "golongan_bahan": e["k"], "untuk_apa": e["u"], "cara_kerja": e["c"],
                        "pendukung": bool(HELPER_TAGS & set(e["t"]))})
            if not HELPER_TAGS & set(e["t"]):
                s_list += [x.strip() for x in re.split(r",? dan (?=me)", e["s"])]
            tags.append(e["t"])
            reaksi += e["r"]; bahaya += e["d"]; hati += e["h"]
        if any("resep" in t for t in tags) and p["golongan"] in ("Obat bebas", "Obat bebas terbatas"):
            hati.insert(0, "Bentuk obat ini dijual bebas, tapi bahan yang sama dalam bentuk lain bisa memerlukan resep.")
        isi.sort(key=lambda i: i["pendukung"])
        jangan = combination_rules(tags, [i["bahan"] for i in isi])
        # merge "jarang" reaction phrase away when real reactions exist
        reaksi = [r for r in reaksi if not (r.startswith("Jarang") and len(set(reaksi)) > 1)]
        s_list = _uniq(s_list)
        ringkasan = ("Untuk " + (", ".join(s_list[:-1]) + (", dan " if len(s_list) > 2 else " dan ") + s_list[-1] if len(s_list) > 1 else s_list[0]) + ".") if s_list else None
        return {
            "ditemukan": True,
            "nama": p["nama_produk"], "nie": p["nie"],
            "bentuk": p["bentuk_sediaan"], "kemasan": p["kemasan"], "pendaftar": p["pendaftar"],
            "status_bpom": ("Terdaftar di BPOM, izin berlaku sampai " + (_tgl(p["masa_berlaku"]) or "-")) if berlaku
                           else ("Izin edar sudah habis sejak " + (_tgl(p["masa_berlaku"]) or "-") + ". Jangan dibeli sebelum dicek ulang di cekbpom.pom.go.id."),
            "izin_berlaku": berlaku,
            "golongan": p["golongan"], "warna_golongan": warna, "arti_golongan": arti,
            "ringkasan": ringkasan,
            "manfaat": s_list,
            "isi": isi,
            "reaksi_umum": _uniq(reaksi, 5),
            "segera_ke_dokter": _uniq(bahaya + [ALERGI], 4),
            "hati_hati": _uniq(jangan + hati, 6),
            "belum_ada_penjelasan": kosong,
            "pesan_belum_lengkap": ("Penjelasan sederhana untuk sebagian bahan belum tersedia. Tanyakan apoteker sebelum memakai."
                                    if kosong else None),
            "lengkap": not kosong and bool(isi),
            "catatan": PENUTUP,
            "sumber": "Data BPOM (snapshot 2026-09-07) + basis penjelasan OMA (draf, perlu tinjauan apoteker)",
        }

    @staticmethod
    def to_text(c):
        if not c["ditemukan"]: return c["pesan"]
        L = [f"{c['nama']} ({c['bentuk']})", f"{c['status_bpom']} - NIE {c['nie']}", f"{c['golongan']}: {c['arti_golongan']}", ""]
        if c["ringkasan"]: L += [c["ringkasan"], ""]
        L.append("Isi obat:")
        L += [f"- {i['bahan']} ({i['golongan_bahan']}): {i['untuk_apa']} {i['cara_kerja']}" for i in c["isi"]]
        for k in c["belum_ada_penjelasan"]:
            L.append(f"- {k['bahan']}: " + (k["kelompok"] + ". " if k["kelompok"] else "") + "Penjelasan sederhana belum tersedia.")
        if c["pesan_belum_lengkap"]: L += ["", c["pesan_belum_lengkap"]]
        for title, key in [("Reaksi yang mungkin terasa:", "reaksi_umum"), ("Segera hentikan dan ke dokter bila:", "segera_ke_dokter"), ("Hati-hati:", "hati_hati")]:
            if c[key]: L += ["", title] + [f"- {x}" for x in c[key]]
        L += ["", c["catatan"]]
        return "\n".join(L)

if __name__ == "__main__":
    import sys, json
    ex = Explainer(sys.argv[1])
    for n in sys.argv[2:]:
        print(ex.to_text(ex.explain(n))); print("-" * 60)
