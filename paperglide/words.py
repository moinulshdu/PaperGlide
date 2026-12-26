"""Names and rules for reading science aloud: units, elements, symbols and numbers. No other part of the app is needed here."""
import re

GREEK = dict(zip("αβγδεζηθικλμνξοπρστυφχψωϕϵϑϱς", (
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega phi epsilon theta rho sigma").split()))
GREEK.update({"Γ": "gamma", "Δ": "delta", "∆": "delta", "Θ": "theta", "Λ": "lambda", "Ξ": "xi", "Π": "pi", "Σ": "sigma", "Φ": "phi", "Ψ": "psi",
              "Ω": "omega", "Ω": "omega", "µ": "mu", "Υ": "upsilon"})
SYMBOL = {"=": "equals", "+": "plus", "−": "minus", "±": "plus or minus", "∓": "minus or plus", "×": "times", "·": "times", "⋅": "times", "∗": "times", "÷": "divided by",
          "<": "is less than", ">": "is greater than", "≤": "is at most", "≥": "is at least", "⩽": "is at most", "⩾": "is at least", "≪": "is much less than", "≫": "is much greater than",
          "≈": "is approximately", "≃": "is approximately", "≅": "is approximately", "∼": "about", "~": "about", "∝": "is proportional to", "≠": "is not equal to", "≡": "is defined as",
          "→": "goes to", "←": "from", "↔": "is in balance with", "⇌": "is in equilibrium with", "∞": "infinity", "∂": "partial", "∇": "del", "∈": "in", "∑": "the sum", "∏": "the product",
          "∫": "the integral", "√": "the square root of", "ℏ": "h-bar", "ħ": "h-bar", "ℓ": "l", "′": "prime", "″": "double prime", "°": "degrees", "Å": "angstrom", "Å": "angstrom",
          "†": "dagger", "‡": "", "§": "section", "∥": "parallel", "⊥": "perpendicular", "∀": "for all", "∃": "there is", "⟨": "", "⟩": "", "…": "and so on", "⋯": "and so on", "•": "", "%": "percent", "&": "and"}

# unit: (one, many)
UNITS = {
    "nm": "nanometer", "µm": "micrometer", "μm": "micrometer", "um": "micrometer", "mm": "millimeter", "cm": "centimeter", "m": "meter", "km": "kilometer", "pm": "picometer", "fm": "femtometer",
    "Å": "angstrom", "Å": "angstrom", "s": "second", "ms": "millisecond", "µs": "microsecond", "μs": "microsecond", "ns": "nanosecond", "ps": "picosecond", "fs": "femtosecond",
    "min": "minute", "h": "hour", "hr": "hour", "hrs": "hour", "d": "day", "K": "kelvin", "mK": "millikelvin", "eV": "electron volt", "meV": "milli electron volt", "keV": "kilo electron volt", "MeV": "mega electron volt",
    "J": "joule", "kJ": "kilojoule", "mJ": "millijoule", "nJ": "nanojoule", "pJ": "picojoule", "µJ": "microjoule", "μJ": "microjoule", "kcal": "kilocalorie", "cal": "calorie", "W": "watt", "mW": "milliwatt", "kW": "kilowatt", "µW": "microwatt", "μW": "microwatt",
    "V": "volt", "mV": "millivolt", "kV": "kilovolt", "A": "ampere", "mA": "milliampere", "µA": "microampere", "μA": "microampere", "nA": "nanoampere", "pA": "picoampere", "mHz": "millihertz", "\u00b5V": "microvolt", "\u03bcV": "microvolt", "\u00b5eV": "micro electron volt", "\u03bceV": "micro electron volt", "G\u03a9": "gigaohm", "G\u2126": "gigaohm", "M\u2126": "megaohm", "k\u2126": "kiloohm", "Hz": "hertz", "kHz": "kilohertz", "MHz": "megahertz", "GHz": "gigahertz", "THz": "terahertz",
    "g": "gram", "mg": "milligram", "kg": "kilogram", "µg": "microgram", "μg": "microgram", "L": "liter", "mL": "milliliter", "ml": "milliliter", "µL": "microliter", "μL": "microliter", "µl": "microliter", "μl": "microliter", "nL": "nanoliter", "l": "liter",
    "mol": "mole", "mmol": "millimole", "µmol": "micromole", "μmol": "micromole", "nmol": "nanomole", "M": "molar", "mM": "millimolar", "pM": "picomolar", "µM": "micromolar", "μM": "micromolar", "nM": "nanomolar",
    "Pa": "pascal", "kPa": "kilopascal", "MPa": "megapascal", "GPa": "gigapascal", "bar": "bar", "mbar": "millibar", "atm": "atmosphere", "Torr": "torr", "mTorr": "millitorr", "N": "newton", "T": "tesla", "mT": "millitesla",
    "C": "coulomb", "F": "farad", "Ω": "ohm", "Ω": "ohm", "kΩ": "kiloohm", "MΩ": "megaohm", "S": "siemens", "rpm": "revolution per minute", "ppm": "part per million", "ppb": "part per billion", "Da": "dalton", "kDa": "kilodalton",
    "wt": "weight", "vol": "volume", "°C": "degree Celsius", "°F": "degree Fahrenheit", "°": "degree", "dpi": "dot per inch", "fps": "frame per second", "GB": "gigabyte", "MB": "megabyte", "px": "pixel", "sr": "steradian", "rad": "radian", "mrad": "milliradian", "dB": "decibel"}
SAME = {"kelvin", "millihertz", "millikelvin", "molar", "millimolar", "micromolar", "nanomolar", "hertz", "kilohertz", "megahertz", "gigahertz", "terahertz", "siemens", "weight", "volume", "torr", "millitorr", "bar"}
ONLY_AFTER_NUMBER = {"m", "s", "h", "d", "K", "J", "W", "V", "A", "g", "L", "M", "N", "T", "C", "F", "S", "min", "cal", "bar", "um", "ms", "hr", "hrs", "wt", "vol", "MB", "px", "rad", "sr", "ps", "ns", "fs", "pm", "fm", "mm", "km", "cm", "dB", "Da", "mol", "mg", "l"}


def unit_word(u, many=True):
    n = UNITS[u]
    if not many or n in SAME:
        return n
    head, _, tail = n.partition(" ")
    if n.startswith(("degree ", "part ", "revolution ", "dot ", "frame ")) or not tail:
        return head + "s" + (" " + tail if tail else "")
    return n + "s"


ELEMENTS = dict(p.split(":") for p in (
    "H:hydrogen He:helium Li:lithium Be:beryllium B:boron C:carbon N:nitrogen O:oxygen F:fluorine Ne:neon Na:sodium Mg:magnesium Al:aluminum Si:silicon P:phosphorus S:sulfur Cl:chlorine Ar:argon "
    "K:potassium Ca:calcium Sc:scandium Ti:titanium V:vanadium Cr:chromium Mn:manganese Fe:iron Co:cobalt Ni:nickel Cu:copper Zn:zinc Ga:gallium Ge:germanium As:arsenic Se:selenium Br:bromine Kr:krypton "
    "Rb:rubidium Sr:strontium Y:yttrium Zr:zirconium Nb:niobium Mo:molybdenum Tc:technetium Ru:ruthenium Rh:rhodium Pd:palladium Ag:silver Cd:cadmium In:indium Sn:tin Sb:antimony Te:tellurium I:iodine Xe:xenon "
    "Cs:cesium Ba:barium La:lanthanum Ce:cerium Pr:praseodymium Nd:neodymium Sm:samarium Eu:europium Gd:gadolinium Tb:terbium Dy:dysprosium Ho:holmium Er:erbium Tm:thulium Yb:ytterbium Lu:lutetium "
    "Hf:hafnium Ta:tantalum W:tungsten Re:rhenium Os:osmium Ir:iridium Pt:platinum Au:gold Hg:mercury Tl:thallium Pb:lead Bi:bismuth U:uranium Th:thorium").split())
IDE = {"S": "sulfide", "Se": "selenide", "Te": "telluride", "O": "oxide", "Cl": "chloride", "Br": "bromide", "I": "iodide", "F": "fluoride", "N": "nitride", "P": "phosphide", "As": "arsenide", "Sb": "antimonide", "C": "carbide", "H": "hydride"}
NONMETAL = set("H C N O F P S Cl Se Br I Te As He Ne Ar Kr Xe".split())
COUNT = ["", "mono", "di", "tri", "tetra", "penta", "hexa", "hepta", "octa", "nona", "deca"]
COMPOUNDS = {"H2O": "water", "D2O": "heavy water", "CO2": "carbon dioxide", "CO": "carbon monoxide", "O2": "oxygen", "N2": "nitrogen", "H2": "hydrogen", "Ar": "argon", "He": "helium", "NaOH": "sodium hydroxide", "KOH": "potassium hydroxide",
             "HCl": "hydrochloric acid", "H2SO4": "sulfuric acid", "HNO3": "nitric acid", "NH3": "ammonia", "NH4Cl": "ammonium chloride", "CH4": "methane", "CH3OH": "methanol", "CHCl3": "chloroform", "CDCl3": "deuterated chloroform", "C6D6": "deuterated benzene",
             "SiO2": "silica", "Fe3O4": "magnetite", "NaBH4": "sodium borohydride", "H2O2": "hydrogen peroxide", "NaCl": "sodium chloride", "PbSO4": "lead sulfate", "CdSO4": "cadmium sulfate", "CaCO3": "calcium carbonate", "BN": "boron nitride", "GaN": "gallium nitride",
             "MoS2": "molybdenum disulfide", "WS2": "tungsten disulfide", "WSe2": "tungsten diselenide", "MoSe2": "molybdenum diselenide", "NH4": "ammonium", "SiGe": "silicon germanium", "NO2": "nitrogen dioxide", "SO2": "sulfur dioxide", "CS2": "carbon disulfide", "AgNO3": "silver nitrate"}


def compound(t):
    """"CdSe" -> "cadmium selenide"; None when it is not a simple inorganic formula."""
    if t in COMPOUNDS:
        return COMPOUNDS[t]
    m = re.fullmatch(r"(.*[a-z].*)X\d?", t)                         # CsPbX3: any halide
    if m:
        first = re.findall(r"([A-Z][a-z]?)(\d*)", m.group(1))
        if "".join(a + b for a, b in first) == m.group(1) and len(first) < 4 and all(a in ELEMENTS and a not in NONMETAL for a, _ in first):
            return " ".join([ELEMENTS[a] for a, _ in first] + ["halide"])
    parts = re.findall(r"([A-Z][a-z]?)(\d*)", t)
    if len(parts) < 2 or "".join(a + b for a, b in parts) != t or any(a not in ELEMENTS for a, _ in parts) or len(parts) > 4:
        return None
    if not re.search(r"[a-z]", t) or parts[-1][0] not in IDE or parts[0][0] in NONMETAL or any(p[0] in NONMETAL for p in parts[:-1]):
        return None
    last, n = parts[-1]
    end = IDE[last]
    k = int(n) if n else 1
    if last == "O" and len(parts) == 2 and not parts[0][1] and 2 <= k <= 5:
        end = COUNT[k].rstrip("a" if k > 3 else "") + end
    return " ".join([ELEMENTS[a] for a, _ in parts[:-1]] + [end])


# ---------------------------------------------------------------- numbers
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def cardinal(n):
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " hundred" + (" " + cardinal(n % 100) if n % 100 else "")
    for v, w in ((10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= v:
            return cardinal(n // v) + " " + w + (" " + cardinal(n % v) if n % v else "") if n < 10 ** 15 else " ".join(_ONES[int(c)] for c in str(n))


def ordinal(n):
    w = cardinal(n)
    head, sep, last = w.rpartition("-") if "-" in w.split(" ")[-1] else w.rpartition(" ")
    last = _ORD.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return head + sep + last


def number(t, year=False):
    """"3.20" -> "three point two zero"."""
    t = t.replace("\u2009", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    whole, _, dec = t.partition(".")
    whole = whole or "0"
    if not whole.isdigit() or dec and not dec.isdigit():
        return t
    if dec:
        return cardinal(int(whole)) + " point " + " ".join(_ONES[int(c)] for c in dec)
    n = int(whole)
    if len(whole) > 1 and whole[0] == "0":
        return " ".join(_ONES[int(c)] for c in whole)
    if year and 1100 <= n <= 2099 and not 2000 <= n <= 2009:
        a, b = divmod(n, 100)
        return cardinal(a) + " " + ("hundred" if b == 0 else ("oh " if b < 10 else "") + cardinal(b))
    return cardinal(n)
