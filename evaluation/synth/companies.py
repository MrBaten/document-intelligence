"""Fictional companies, addresses and goods. Every name here is made up."""

import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Country:
    currency: str
    tax_name: str
    tax_rate: str
    number_format: str
    displays: tuple[str, ...]
    date_formats: tuple[str, ...]
    ambiguous_format: str
    cities: tuple[str, ...]
    streets: tuple[str, ...]
    street_first: bool
    phone: str
    tax_id: str
    paper: str = "a4"


COUNTRIES = {
    "US": Country(
        "USD", "Sales tax", "8.25", "en", ("symbol", "symbol", "code_prefix"),
        ("mdy_slash", "mdy_text", "mdy_text"), "mdy_slash",
        ("Dayton, OH 45402", "Boise, ID 83702", "Tulsa, OK 74103", "Reno, NV 89501"),
        ("Juniper Mill Road", "Old Foundry Ave", "Larkspur Street", "Copperline Blvd"),
        False, "(555) 555-01{}", "EIN 00-{}", "letter",
    ),
    "CA": Country(
        "CAD", "GST", "5", "en", ("code_prefix", "code_suffix"),
        ("iso", "mdy_text"), "mdy_slash",
        ("Guelph, ON N1H 0A0", "Red Deer, AB T4N 0A0"),
        ("Tamarack Crescent", "Portage Lane", "Snowgoose Road"),
        False, "+1 555 555 01{}", "GST/HST 00000 {} RT0001", "letter",
    ),
    "GB": Country(
        "GBP", "VAT", "20", "en", ("symbol", "symbol", "code_prefix"),
        ("dmy_slash", "dmy_text", "dmy_abbr"), "dmy_slash",
        ("Leeds LS1 0ZZ", "Norwich NR1 0ZZ", "Bristol BS1 0ZZ", "Cardiff CF10 0ZZ"),
        ("Tanners Yard", "Quarrybank Road", "Mill Weir Lane", "Osier Street"),
        False, "+44 1632 96{}{}", "VAT Reg GB 000 {} 00",
    ),
    "IE": Country(
        "EUR", "VAT", "23", "en", ("symbol", "code_prefix"),
        ("dmy_text", "dmy_abbr", "dmy_slash"), "dmy_slash",
        ("Limerick V94 0000", "Galway H91 0000"),
        ("Harbour Row", "Curlew Quay", "Saltmarsh Road"),
        False, "+353 20 91{} {}", "VAT IE 0{}00XX",
    ),
    "DE": Country(
        "EUR", "VAT", "19", "eu", ("symbol_suffix", "code_suffix", "code_prefix"),
        ("dmy_dot", "dmy_dot", "iso"), "dmy_dot",
        ("04109 Leipzig", "90402 Nürnberg", "28195 Bremen"),
        ("Lindenhofstraße", "Am Alten Speicher", "Kastanienweg", "Werkhofgasse"),
        True, "+49 30 23125 {}{}", "USt-IdNr. DE000{}000",
    ),
    "NL": Country(
        "EUR", "VAT", "21", "eu", ("symbol", "code_prefix"),
        ("dmy_dash", "dmy_text"), "dmy_dash",
        ("3511 AA Utrecht", "9711 AA Groningen"),
        ("Molenkade", "Wilgenpad", "Oude Sluisweg"),
        True, "+31 85 0{} {}", "BTW NL000{}000B00",
    ),
    "FR": Country(
        "EUR", "VAT", "20", "fr", ("symbol_suffix", "code_suffix"),
        ("dmy_slash", "dmy_text"), "dmy_slash",
        ("69002 Lyon", "35000 Rennes", "31000 Toulouse"),
        ("rue des Tilleuls", "quai du Vieux Moulin", "impasse des Forgerons"),
        False, "+33 1 99 00 {} {}", "TVA FR00 000 {} 000",
    ),
    "CH": Country(
        "CHF", "VAT", "8.1", "ch", ("code_prefix",),
        ("dmy_dot", "dmy_text"), "dmy_dot",
        ("8004 Zürich", "3011 Bern"),
        ("Gerbergasse", "Rebhaldenweg", "Seefeldplatz"),
        True, "+41 44 000 {} {}", "CHE-000.{}.000 MWST",
    ),
    "SE": Country(
        "SEK", "VAT", "25", "fr", ("code_suffix", "code_prefix"),
        ("iso", "iso", "dmy_abbr"), "dmy_slash",
        ("411 03 Göteborg", "753 20 Uppsala"),
        ("Björkallén", "Fiskargatan", "Norra Kajen"),
        True, "+46 8 465 004 {}{}", "VAT SE000000{}00",
    ),
    "IN": Country(
        "INR", "GST", "18", "in", ("symbol", "code_prefix"),
        ("dmy_dash", "dmy_short", "dmy_slash"), "dmy_dash",
        ("Pune 411001", "Coimbatore 641001", "Jaipur 302001"),
        ("Neem Tree Marg", "Old Mill Compound", "Lotus Tank Road"),
        False, "+91 00000 {}{}", "GSTIN 00XXXXX{}X0Z0",
    ),
    "AU": Country(
        "AUD", "GST", "10", "en", ("code_prefix", "code_suffix"),
        ("dmy_slash", "dmy_abbr"), "dmy_slash",
        ("Geelong VIC 3220", "Hobart TAS 7000"),
        ("Bluegum Parade", "Wattlebird Drive", "Jetty Road"),
        False, "+61 2 5550 {}{}", "ABN 00 000 {} 000",
    ),
    "AE": Country(
        "AED", "VAT", "5", "en", ("code_prefix",),
        ("dmy_text", "dmy_abbr"), "dmy_slash",
        ("Sharjah", "Ras Al Khaimah"),
        ("Falcon Dune Street", "Pearl Dhow Road"),
        False, "+971 4 000 {}{}", "TRN 100000000{}00",
    ),
    "JP": Country(
        "JPY", "Consumption tax", "10", "en", ("symbol", "code_suffix"),
        ("iso", "dmy_abbr"), "dmy_slash",
        ("Kobe 650-0001", "Sendai 980-0001"),
        ("Kawabata-dori", "Minato-machi"),
        False, "+81 3-0000-{}{}", "Reg. T0000000{}000",
    ),
}  # fmt: skip


@dataclass(frozen=True)
class Company:
    name: str
    country: str
    sector: str = ""


@dataclass(frozen=True)
class Party:
    name: str
    address: list[str]
    phone: str = ""
    email: str = ""
    tax_id: str = ""


@dataclass(frozen=True)
class Product:
    description: str
    unit: str
    low: str
    high: str
    fractional: bool = False


@dataclass(frozen=True)
class CompanyPool:
    suppliers: list[Company]
    shops: list[Company]
    customers: list[Company] = field(default_factory=list)


DEV = CompanyPool(
    suppliers=[
        Company("Thistlewick Office Supply Co.", "US", "office"),
        Company("Copperfen Electrical Wholesale Ltd", "GB", "electrical"),
        Company("Brauhner & Söhne Werkzeugbau GmbH", "DE", "workshop"),
        Company("Quillmoor Digital Services LLC", "US", "it"),
        Company("Atelier Vaucresson SARL", "FR", "print"),
        Company("Saltholm Catering ApS & Co", "IE", "catering"),
        Company("Narmada Weave Exports Pvt. Ltd.", "IN", "textile"),
        Company("Ostrand Facility Care AB", "SE", "cleaning"),
        Company("Pinecrook Building Materials Inc.", "CA", "building"),
    ],
    shops=[
        Company("The Marigold Pantry", "GB", "grocery"),
        Company("Bluebottle Lane Coffee", "US", "cafe"),
        Company("Fernhollow Hardware", "US", "hardware"),
    ],
    customers=[
        Company("Larkbridge Community Trust", "GB"),
        Company("Vantor Mills Inc.", "US"),
        Company("Hollin & Ashdown LLP", "GB"),
        Company("Steinacker Logistik GmbH", "DE"),
        Company("Merrowdale School District", "US"),
        Company("Coqueline Hôtels SAS", "FR"),
        Company("Peregrine Dental Group", "CA"),
        Company("Osmund Kjeller Rederi AB", "SE"),
    ],
)

TEST = CompanyPool(
    suppliers=[
        Company("Wexcombe Stationers & Sons", "GB", "office"),
        Company("Ravensmoor Lighting PLC", "GB", "electrical"),
        Company("Drossel Präzisionsteile KG", "DE", "workshop"),
        Company("Hexapine Software, Inc.", "US", "it"),
        Company("Imprimerie Castelroux", "FR", "print"),
        Company("Bramblecote Fine Foods Ltd.", "IE", "catering"),
        Company("Kaveri Loomworks Private Limited", "IN", "textile"),
        Company("Sahyadri Office Systems", "IN", "office"),
        Company("Deccan Spark Electricals LLP", "IN", "electrical"),
        Company("Nordkap Renhold & Drift AB", "SE", "cleaning"),
        Company("Tallgrass Lumber & Stone", "US", "building"),
        Company("Mistral Vallée Équipements SA", "CH", "workshop"),
        Company("Zeedijk Grafisch Bedrijf B.V.", "NL", "print"),
        Company("Coolabah Site Services Pty Ltd", "AU", "building"),
        Company("Al Noor Meridian Trading LLC", "AE", "electrical"),
        Company("Hoshikawa Instruments K.K.", "JP", "medical"),
        Company("O'Dwyer-Quill Medical Supplies", "IE", "medical"),
        Company("Cinderwick IT Consulting", "CA", "it"),
        Company("7 Oaks Janitorial Group", "US", "cleaning"),
    ],
    shops=[
        Company("Pepperpot & Rye Delicatessen", "GB", "grocery"),
        Company("Tin Kettle Diner", "US", "cafe"),
        Company("Nailhead Bros. DIY", "GB", "hardware"),
        Company("Café Lumenne", "FR", "cafe"),
        Company("Greenfinch Market", "AU", "grocery"),
    ],
    customers=[
        Company("Ashgrove & Tarrant Solicitors", "GB"),
        Company("Bellweather Clinics, LLC", "US"),
        Company("Kestrel Point Marina", "US"),
        Company("Wolkenried Verlag GmbH", "DE"),
        Company("Fondation Marbeuil", "FR"),
        Company("Jacaranda Early Learning Centre", "AU"),
        Company("Indigo Fort Hospitality Pvt Ltd", "IN"),
        Company("Møllebakken Eiendom AB", "SE"),
        Company("Strandvliet Architecten B.V.", "NL"),
        Company("Tarn Hows Brewing Company", "GB"),
        Company("Gulf Heron Contracting LLC", "AE"),
        Company("St. Aldric's Hospital", "IE"),
        Company("Ptarmigan Outdoor Gear Ltd", "CA"),
    ],
)

CATALOGUE = {
    "office": [
        Product("A4 copier paper 80 g/m², box of 5 reams", "box", "18", "32"),
        Product("Gel pens, medium point, pack of 12", "pack", "6", "14"),
        Product("Lever arch file, 75 mm spine", "pcs", "2.10", "4.90"),
        Product("Adjustable monitor stand with cable tray", "pcs", "28", "64"),
        Product("Toner cartridge, black, high yield", "pcs", "58", "129"),
        Product("Self-seal envelopes C5, box of 500", "box", "16", "29"),
        Product("Whiteboard 120 x 90 cm, magnetic", "pcs", "44", "98"),
    ],
    "electrical": [
        Product("Twin and earth cable 2.5 mm², 100 m drum", "drum", "62", "118"),
        Product("LED panel 600 x 600, 36 W, 4000 K", "pcs", "19", "46"),
        Product("Miniature circuit breaker 32 A type B", "pcs", "3.80", "9.40"),
        Product("Cable ties 300 mm, pack of 100", "pack", "2.60", "5.20"),
        Product("Surface pattress box, 2 gang", "pcs", "1.15", "2.85"),
        Product("Emergency exit luminaire, self test", "pcs", "38", "82"),
    ],
    "workshop": [
        Product("Hex bolt M10 x 60, zinc plated", "pcs", "0.18", "0.74"),
        Product("Carbide end mill 8 mm, 4 flute", "pcs", "21", "57"),
        Product("Deep groove ball bearing 6204", "pcs", "4.20", "11.80"),
        Product("Cutting fluid concentrate, 20 l", "can", "74", "138"),
        Product("Clamping set 58 pieces, T-slot 14 mm", "set", "66", "145"),
        Product("Milling work according to drawing", "h", "68", "96", True),
    ],
    "it": [
        Product("Senior developer time", "h", "95", "165", True),
        Product("Managed backup, per server and month", "month", "24", "85"),
        Product("Firewall review and written report", "h", "110", "180", True),
        Product("Support plan, business hours", "month", "180", "640"),
        Product("Single sign-on configuration", "h", "90", "150", True),
        Product("Cloud storage, 1 TB block", "TB", "19", "42"),
    ],
    "print": [
        Product("Flyers A5, 135 g gloss, 4/4 colours", "1000", "39", "92"),
        Product("Business cards, matt laminated", "250", "24", "58"),
        Product("Brochure 16 pages, saddle stitched", "pcs", "1.35", "3.95"),
        Product("Roll-up banner 85 x 200 cm", "pcs", "54", "118"),
        Product("Artwork correction", "h", "45", "78", True),
        Product("Window lettering, cut vinyl", "m²", "32", "69", True),
    ],
    "catering": [
        Product("Buffet lunch, per person", "pers", "14.50", "28"),
        Product("Coffee and pastry service, per person", "pers", "4.80", "9.60"),
        Product("Service staff", "h", "19", "34", True),
        Product("Table linen, white, rental", "pcs", "3.20", "7.50"),
        Product("Smoked salmon platter, serves 10", "pcs", "46", "88"),
        Product("Still mineral water 0.75 l", "btl", "1.60", "3.40"),
    ],
    "textile": [
        Product("Cotton cambric, bleached, 58 inch", "m", "92", "210", True),
        Product("Block printed table runner", "pcs", "240", "620"),
        Product("Handloom cushion cover 40 x 40 cm", "pcs", "165", "430"),
        Product("Khadi stole, natural dye", "pcs", "380", "940"),
        Product("Packing in moisture barrier bags", "ctn", "55", "120"),
    ],
    "cleaning": [
        Product("Office cleaning, evening shift", "h", "24", "41", True),
        Product("Window cleaning, exterior", "m²", "1.90", "4.60", True),
        Product("Microfibre mop heads, pack of 10", "pack", "28", "52"),
        Product("Hand soap refill 5 l", "can", "11", "24"),
        Product("Carpet shampoo treatment", "m²", "3.10", "6.80", True),
        Product("Waste sacks 120 l, roll of 25", "roll", "4.40", "8.90"),
    ],
    "building": [
        Product("Portland cement, 25 kg bag", "bag", "6.20", "12.40"),
        Product("Framing timber 2x4, 8 ft", "pcs", "3.60", "8.80"),
        Product("Plasterboard 12.5 mm, 2400 x 1200", "sheet", "9.80", "18.50"),
        Product("Washed gravel 10-20 mm", "t", "38", "64", True),
        Product("Mini excavator hire with operator", "day", "310", "495"),
        Product("Mineral wool insulation 100 mm", "roll", "24", "47"),
    ],
    "medical": [
        Product("Nitrile gloves, size M, box of 100", "box", "7.50", "15"),
        Product("Digital thermometer, flexible tip", "pcs", "6.40", "14.80"),
        Product("Sterile gauze swabs 10 x 10 cm", "pack", "3.10", "7.20"),
        Product("Aneroid blood pressure monitor", "pcs", "32", "79"),
        Product("Examination couch roll, 50 m", "roll", "4.90", "9.80"),
        Product("Sharps container 5 l", "pcs", "3.70", "8.60"),
    ],
    "grocery": [
        Product("Sourdough loaf", "", "2.80", "4.90"),
        Product("Vine tomatoes 500g", "", "1.60", "2.95"),
        Product("Mature cheddar", "", "3.40", "6.20"),
        Product("Oat drink 1L", "", "1.50", "2.40"),
        Product("Olive oil 500ml", "", "5.80", "9.90"),
        Product("Free range eggs x12", "", "2.90", "4.60"),
        Product("Honey roast ham", "", "2.70", "5.10"),
        Product("Dark chocolate 100g", "", "1.80", "3.60"),
    ],
    "cafe": [
        Product("Flat white", "", "3.20", "4.80"),
        Product("Almond croissant", "", "2.90", "4.40"),
        Product("Soup of the day", "", "5.50", "8.20"),
        Product("Club sandwich", "", "7.90", "12.50"),
        Product("Iced tea", "", "2.80", "4.20"),
        Product("Carrot cake slice", "", "3.60", "5.40"),
        Product("Side salad", "", "3.50", "5.90"),
    ],
    "hardware": [
        Product("Wood screws 4x40 200pk", "", "4.60", "8.90"),
        Product("Masonry bit 8mm", "", "3.10", "6.70"),
        Product("White spirit 2L", "", "4.90", "8.20"),
        Product("Paint roller set", "", "6.50", "13.40"),
        Product("Sandpaper asst 10pk", "", "2.90", "5.80"),
        Product("Door hinge pair 75mm", "", "3.30", "7.10"),
        Product("LED bulb E27 9W", "", "2.40", "5.60"),
    ],
}  # fmt: skip

GOODS_VARIANTS = [
    "type A", "type B", "grade 2", "recycled", "large", "small", "ref. 2210", "ref. 4875",
]  # fmt: skip
SERVICE_VARIANTS = [f"week {number}" for number in range(14, 22)]


def make_party(company: Company, rng: random.Random) -> Party:
    country = COUNTRIES[company.country]
    street, number = rng.choice(country.streets), rng.randint(2, 240)
    line = f"{street} {number}" if country.street_first else f"{number} {street}"
    slug = "".join(c for c in company.name.lower().split()[0] if c.isascii() and c.isalnum())
    return Party(
        name=company.name,
        address=[line, rng.choice(country.cities)],
        phone=country.phone.format(rng.randint(10, 99), rng.randint(10, 99)),
        email=f"accounts@{slug or 'office'}.example",
        tax_id=country.tax_id.format(rng.randint(100, 999)),
    )
