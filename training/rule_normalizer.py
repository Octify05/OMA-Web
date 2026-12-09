"""Baseline for Model B: the rule-based ingredient normalizer, copied verbatim from OMA-datasets build_oma.py
(SALTS ... norm_ingredient). It produced the bahan_aktif_norm labels, so on clean text it is 100% by construction."""
import re

SALTS = r"""HYDROCHLORIDE MONOHYDRATE|HYDROCHLORIDE DIHYDRATE|HYDROCHLORIDE|HCL|HYDROBROMIDE|HBR|
MALEATE|HYDROGEN MALEATE|SODIUM SUCCINATE|SODIUM PHOSPHATE|DISODIUM|SODIUM|POTASSIUM|CALCIUM|MAGNESIUM|
MESILATE|MESYLATE|BESILATE|BESYLATE|TARTRATE|BITARTRATE|CITRATE|SULFATE|SULPHATE|PHOSPHATE|ACETATE|
FUMARATE|SUCCINATE|LACTATE|GLUCONATE|BROMIDE|BUTYLBROMIDE|NITRATE|DIPROPIONATE|PROPIONATE|VALERATE|
FUROATE|ACETONIDE|TRIHYDRATE|DIHYDRATE|MONOHYDRATE|HEMIHYDRATE|SESQUIHYDRATE|ANHYDROUS|HYCLATE|
TROMETAMOL|TROMETHAMINE|LYSINATE|DIMALEATE|OLAMINE|NAPADISILATE|SESQUATERHYDRATE|PAMOATE|EMBONATE|TOSILATE|TOSYLATE|
CILEXETIL|MEDOXOMIL|AXETIL|PIVOXIL|DISOPROXIL FUMARATE|ALAFENAMIDE|ESTOLATE|ETHYLSUCCINATE|STEARATE|
BISULFATE|HYDROGEN SULFATE|OXALATE|DIHYDROCHLORIDE|PALMITATE|BENZOATE|XINAFOATE|PROPANEDIOL|DIETHYLAMINE|
HEXAHYDRATE|HEPTAHYDRATE|PENTAHYDRATE|HEMIPENTAHYDRATE|MONONITRATE|ANHYDRATE|DISODIUM|SODIUM SALT|
BUFFERED WITH CARBONATE|STERILE|LYOPHILIZED|POWDER|EMULSION|PELLETS?|MICRONIZED|MICRONISED|DRIED|GEL|USP|BP|EP"""
SALT_RE = re.compile(r"\b(" + SALTS.replace("\n", "") + r")\b")
METALS = {"FERROUS","FERRIC","ZINC","CALCIUM","MAGNESIUM","SODIUM","POTASSIUM","ALUMINIUM","ALUMINUM","COPPER","CHROMIUM","LITHIUM","L","D","DL"}
INN_USAN = {
    "cyanocobalamin": "vitamin b12", "aluminium hydroxide": "aluminum hydroxide", "aluminium hydroxide gel": "aluminum hydroxide",
    "dried aluminium hydroxide gel": "aluminum hydroxide", "dextrose": "glucose", "succus liquiritiae": "licorice",
    "ursodeoxycholic acid": "ursodiol", "divalproex": "valproate", "water for injection": "water", "thiamine": "thiamine",
    "aluminium": "aluminum", "diphteria toxoid": "diphtheria toxoid", "simethicone": "simethicone",  # Indonesian/INN name -> name used by US-centric sources (RxNorm, DDInter, openFDA)
    "paracetamol": "acetaminophen", "chlorphenamine": "chlorpheniramine", "dexchlorphenamine": "dexchlorpheniramine",
    "metamizole": "metamizole", "salbutamol": "albuterol", "levosalbutamol": "levalbuterol",
    "glyceryl trinitrate": "nitroglycerin", "adrenaline": "epinephrine", "noradrenaline": "norepinephrine",
    "lignocaine": "lidocaine", "frusemide": "furosemide", "ciclosporin": "cyclosporine",
    "rifampicin": "rifampin", "aciclovir": "acyclovir", "valaciclovir": "valacyclovir",
    "cefalexin": "cephalexin", "cefadroxil": "cefadroxil", "cefalotin": "cephalothin", "cefazolin": "cefazolin",
    "guaiphenesin": "guaifenesin", "pethidine": "meperidine", "hyoscine butylbromide": "butylscopolamine",
    "hyoscine": "scopolamine", "colecalciferol": "cholecalciferol", "amoxycillin": "amoxicillin",
    "sulphamethoxazole": "sulfamethoxazole", "mesalazine": "mesalamine", "thiamazole": "methimazole",
    "isoprenaline": "isoproterenol", "ethinylestradiol": "ethinyl estradiol", "tetracaine": "tetracaine",
    "amethocaine": "tetracaine", "glibenclamide": "glyburide", "bendroflumethiazide": "bendroflumethiazide",
    "orciprenaline": "metaproterenol", "dimeticone": "dimethicone", "simeticone": "simethicone",
    "phytomenadione": "phytonadione", "retinol": "vitamin a", "sodium cromoglicate": "cromolyn",
    "cromoglicic acid": "cromolyn", "clomifene": "clomiphene", "dicycloverine": "dicyclomine",
    "levothyroxine sodium": "levothyroxine", "beclometasone": "beclomethasone", "betametasone": "betamethasone",
    "dexametasone": "dexamethasone", "mometasone": "mometasone", "fluticasone": "fluticasone",
    "busulfan": "busulfan", "chlorprothixene": "chlorprothixene", "trihexyphenidyl": "trihexyphenidyl",
    "oxetacaine": "oxethazaine", "ambroxol": "ambroxol", "bromhexine": "bromhexine",
    "acetylsalicylic acid": "aspirin", "asam mefenamat": "mefenamic acid", "mefenamic acid": "mefenamic acid",
    "piroxicam": "piroxicam", "ibuprofen": "ibuprofen", "caffeine": "caffeine", "cafeine": "caffeine",
    "kofein": "caffeine", "antalgin": "metamizole", "dipyrone": "metamizole", "ctm": "chlorpheniramine",
    "vitamin c": "ascorbic acid", "vitamin b1": "thiamine", "vitamin b6": "pyridoxine", "vitamin b12": "cyanocobalamin",
    "torasemide": "torsemide", "tamsulosin": "tamsulosin", "nitrofural": "nitrofurazone",
    "benzylpenicillin": "penicillin g", "phenoxymethylpenicillin": "penicillin v",
}

def norm_ingredient(raw: str) -> str:
    s = raw.upper().strip().strip(".")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b\d+([.,]\d+)?\s*(MG|G|MCG|IU|ML|%|UNIT|UNITS)\b.*", " ", s)  # drop strengths if inline
    s = re.sub(r"^KOMBINASI-", "", s)
    s = re.sub(r"\b(DRIED|GEL|PASTE|CONCENTRATE|SOLUTION|CRYSTAL)\b", " ", s)
    w = re.sub(r"[^A-Z0-9\- ]", " ", s).split()
    if len(w) >= 2 and w[0] in METALS - {"L", "D", "DL"}:   # a mineral compound: keep cation + anion
        w = [x for x in w if not re.fullmatch(r"(MONO|DI|TRI|HEXA|HEPTA|PENTA|HEMI|SESQUI)?HYDRATE|ANHYDROUS|ANHYDRATE", x)]
        return " ".join(w).lower()
    base = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\- ]", " ", s)).strip()
    stripped = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\- ]", " ", SALT_RE.sub(" ", s))).strip()
    stripped = re.sub(r"\s+\d+(\s+\d+)*$", "", stripped).strip()
    # keep the salt when it IS the active moiety (ferrous fumarate, zinc sulfate, L-arginine ...)
    if not stripped or stripped in METALS or stripped.endswith("-") or len(stripped) < 3:
        stripped = re.sub(r"\s+(MONO|DI|TRI|HEXA|HEPTA|PENTA|HEMI|SESQUI)?HYDRATE$", "", base).strip()
    return stripped.lower()
