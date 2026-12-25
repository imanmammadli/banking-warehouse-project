"""Sabit soraqça məlumatları."""

CURRENCIES = [("AZN", "Azərbaycan manatı"), ("USD", "ABŞ dolları"), ("EUR", "Avro")]
CODES = [c for c, _ in CURRENCIES]
BASE_RATES = {"AZN": 1.0, "USD": 1.7, "EUR": 1.85}

# (şəhər, region, müştəri payı)
CITIES = [
    ("Bakı", "Abşeron", 0.50), ("Sumqayıt", "Abşeron", 0.12), ("Gəncə", "Gəncə-Daşkəsən", 0.11),
    ("Mingəçevir", "Mərkəzi Aran", 0.05), ("Şəki", "Şəki-Zaqatala", 0.04), ("Lənkəran", "Lənkəran-Astara", 0.05),
    ("Şirvan", "Şirvan-Salyan", 0.04), ("Quba", "Quba-Xaçmaz", 0.04), ("Naxçıvan", "Naxçıvan", 0.05),
]
# Bakıda bir neçə filial, qalan şəhərlərdə bir
BRANCHES = (
    [(f"Bakı {d} filialı", "Bakı") for d in ("Mərkəz", "Nərimanov", "Yasamal", "Xətai", "Binəqədi", "Nizami")]
    + [(f"{c} filialı", c) for c, _, _ in CITIES if c != "Bakı"]
)

SALARY, CASH_DEPOSIT, TRANSFER_IN, TRANSFER_OUT, CARD_PURCHASE, ATM, CASH_WITHDRAWAL, UTILITY = range(1, 9)
# id, kod, ad, istiqamət (C: daxil olan, D: çıxan)
TRANSACTION_TYPES = [
    (SALARY, "SALARY", "Maaş", "C"),
    (CASH_DEPOSIT, "CASH_DEPOSIT", "Nağd mədaxil", "C"),
    (TRANSFER_IN, "TRANSFER_IN", "Daxil olan köçürmə", "C"),
    (TRANSFER_OUT, "TRANSFER_OUT", "Göndərilən köçürmə", "D"),
    (CARD_PURCHASE, "CARD_PURCHASE", "Kartla ödəniş", "D"),
    (ATM, "ATM_WITHDRAWAL", "Bankomatdan nağdlaşdırma", "D"),
    (CASH_WITHDRAWAL, "CASH_WITHDRAWAL", "Kassadan nağdlaşdırma", "D"),
    (UTILITY, "UTILITY_PAYMENT", "Kommunal ödəniş", "D"),
]
CREDIT_TYPES = (SALARY, CASH_DEPOSIT, TRANSFER_IN)
CHANNELS = {SALARY: "system", CASH_DEPOSIT: "branch", TRANSFER_IN: "mobile", TRANSFER_OUT: "mobile",
            CARD_PURCHASE: "pos", ATM: "atm", CASH_WITHDRAWAL: "branch", UTILITY: "mobile"}
# Tipik məbləğ (AZN, median) və yayılma
AMOUNTS = {CASH_DEPOSIT: (250, 0.9), TRANSFER_OUT: (80, 1.0), CARD_PURCHASE: (18, 1.0),
           ATM: (100, 0.7), CASH_WITHDRAWAL: (300, 0.8), UTILITY: (25, 0.6)}

MERCHANT_CATEGORIES = ["Supermarket", "Restoran", "Geyim", "Elektronika", "Aptek", "Yanacaq",
                       "Təhsil", "Əyləncə", "Səyahət", "Ev əşyaları"]
SEGMENTS = ["mass", "affluent", "premium"]
SEGMENT_P = [0.80, 0.15, 0.05]
SEGMENT_MULT = {"mass": 1.0, "affluent": 2.2, "premium": 5.0}
