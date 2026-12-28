"""Entity value pools for the generator.

Every pool is split by a stable hash into a train side (about 80%) and a test side (about
20%). Records in the test and adversarial splits only draw from the test side, so no
identifier value seen in training ever appears at test time. Person names are common
Pakistani names; organisations are invented from parts so no real company is described
as a harasser's workplace. Areas and landmarks are real, since place names are not
personal data on their own.
"""

import hashlib
import random
import string

FEMALE = """Ayesha Fatima Zainab Maryam Hira Sana Iqra Amna Mahnoor Rabia Sadia Nida Kiran Bushra Saima
Asma Farah Huma Javeria Komal Laiba Mehwish Nimra Rida Samina Shazia Tahira Uzma Warda Yusra Aiman
Alishba Anum Areeba Arooj Ayat Bisma Daniya Eman Esha Fiza Ghazala Hafsa Hania Hareem Iram Isha Kainat
Khadija Lubna Madiha Maham Maira Malaika Manahil Momina Muqaddas Nabeela Naila Nazia Noor Rimsha Rukhsana
Saba Sadaf Sahar Saman Sameen Shaista Sidra Sobia Sumaira Tayyaba Tehreem Umaima Urooj Wajiha Zara Zoya
Aqsa Afshan Anam Bano Dua Fozia Gul Ifrah Insha Jaweria Kashaf Mahrukh Mehak Misbah Nageen Parveen Quratulain
Rafia Raheela Shamsa Shumaila Tooba Ume Yasmin Zahida Zubaida Naheed Sumbul Shabnam Robina Nadia Erum""".split()

MALE = """Ahmed Ali Hassan Hussain Imran Kamran Usman Bilal Faisal Hamza Junaid Kashif Naveed Omer Rizwan
Saad Salman Shahid Tariq Waqas Yasir Zubair Adeel Asad Atif Babar Danish Ehsan Fahad Farhan Ghulam Haris
Irfan Jawad Khurram Mohsin Nadeem Qasim Rashid Sajid Shahzad Tahir Umair Wahab Zeeshan Abdullah Adnan Aftab
Amjad Arsalan Awais Azhar Fawad Haider Hammad Ijaz Iqbal Javed Kaleem Khalid Mansoor Mubashir Mudassar Nasir
Noman Obaid Pervaiz Raheel Rehan Saqib Shafiq Shakeel Sohail Talha Tanveer Wasim Yousaf Zafar Zahid Aamir
Akbar Anwar Arif Ashfaq Asim Baber Dawood Fazal Habib Hamid Jamal Liaquat Majid Mazhar Nauman Rafiq Rauf
Riaz Sarfraz Shoaib Sikandar Taimoor Wajid Waseem Younis Zain Ammar Shehzad Gulzar""".split()

SURNAMES = """Khan Ahmed Malik Sheikh Qureshi Butt Chaudhry Raza Siddiqui Hashmi Mirza Baig Abbasi Awan
Bhatti Cheema Dar Gill Gondal Hussain Iqbal Jutt Kazmi Khawaja Lodhi Memon Mughal Naqvi Niazi Paracha
Rajput Rana Rehman Riaz Saleem Shah Soomro Syed Tarar Warraich Yousafzai Zaidi Afridi Ansari Arain
Bajwa Bukhari Durrani Farooqi Gilani Jamali Javed Kakar Khattak Leghari Mahmood Mehmood Mengal Nawaz
Rizvi Sandhu Shaikh Sultan Tiwana Usmani Wattoo Zardari Baloch Chandio Dogar Ghauri Jaffri Kiyani""".split()

# city -> (province, areas, landmarks). Areas and landmarks are LOCATION spans; the city is not.
CITIES: dict[str, tuple[str, list[str], list[str]]] = {
    "Lahore": ("Punjab", ["Gulberg", "DHA Phase 5", "Johar Town", "Model Town", "Iqbal Town", "Shadman",
        "Samanabad", "Township", "Wapda Town", "Garden Town", "Faisal Town", "Ichhra", "Allama Iqbal Town",
        "Cavalry Ground", "Valencia Town", "Bahria Town Lahore"], ["Liberty Market", "Hafeez Centre",
        "Packages Mall", "Anarkali Bazaar", "MM Alam Road", "Emporium Mall", "Kalma Chowk", "Thokar Niaz Baig",
        "Mall Road", "Ichhra Bazaar", "Main Boulevard Gulberg", "Barkat Market"]),
    "Karachi": ("Sindh", ["Clifton", "DHA Phase 6", "Gulshan-e-Iqbal", "North Nazimabad", "PECHS", "Saddar",
        "Korangi", "Malir", "Nazimabad", "Gulistan-e-Jauhar", "Bahadurabad", "Federal B Area", "Lyari",
        "Shah Faisal Colony", "Defence View"], ["Tariq Road", "Dolmen Mall Clifton", "Zainab Market",
        "Lucky One Mall", "Do Darya", "Sea View", "Numaish Chowrangi", "Empress Market", "Hyderi Market",
        "Boat Basin", "Millennium Mall"]),
    "Islamabad": ("ICT", ["F-7", "F-10", "G-9", "G-11", "I-8", "E-11", "G-13", "F-6", "I-10", "G-6",
        "PWD Colony", "DHA Phase 2 Islamabad"], ["Blue Area", "Centaurus Mall", "Jinnah Super Market",
        "Aabpara Market", "Faisal Mosque", "Kohsar Market", "Giga Mall", "Safa Gold Mall", "F-9 Park"]),
    "Rawalpindi": ("Punjab", ["Satellite Town", "Bahria Town Phase 7", "Westridge", "Chaklala Scheme 3",
        "Gulraiz", "Dhoke Kala Khan", "Saddar Rawalpindi"], ["Raja Bazaar", "Commercial Market",
        "Committee Chowk", "Murree Road", "Liaquat Bagh", "Faizabad Interchange"]),
    "Faisalabad": ("Punjab", ["Peoples Colony", "Madina Town", "Gulberg Faisalabad", "Jinnah Colony",
        "Samanabad Faisalabad", "Batala Colony"], ["D Ground", "Clock Tower", "Kotwali Road",
        "Lyallpur Galleria", "Susan Road"]),
    "Multan": ("Punjab", ["Gulgasht Colony", "Shah Rukn-e-Alam Colony", "Bosan Road", "New Multan",
        "Mumtazabad"], ["Hussain Agahi Bazaar", "Chowk Kumharan", "Mall of Multan", "Ghanta Ghar Multan"]),
    "Peshawar": ("Khyber Pakhtunkhwa", ["Hayatabad", "University Town", "Gulbahar", "Board Bazaar area",
        "Warsak Road", "Dalazak Road"], ["Qissa Khwani Bazaar", "Saddar Bazaar Peshawar", "Khyber Bazaar",
        "Deans Trade Centre", "Firdous Cinema Chowk"]),
    "Quetta": ("Balochistan", ["Satellite Town Quetta", "Jinnah Town", "Samungli Road", "Shahbaz Town",
        "Brewery Road"], ["Jinnah Road", "Liaquat Bazaar", "Millennium Mall Quetta", "Prince Road"]),
    "Hyderabad": ("Sindh", ["Latifabad", "Qasimabad", "Hirabad", "Citizen Colony"], ["Resham Bazaar",
        "Shahi Bazaar", "Auto Bhan Road"]),
    "Sialkot": ("Punjab", ["Cantt Sialkot", "Model Town Sialkot", "Rangpura"], ["Kashmir Road", "Allama Iqbal Chowk"]),
    "Gujranwala": ("Punjab", ["Satellite Town Gujranwala", "Peoples Colony Gujranwala", "Model Town Gujranwala"],
        ["GT Road Gujranwala", "Sheranwala Bagh"]),
    "Abbottabad": ("Khyber Pakhtunkhwa", ["Mandian", "Jinnahabad", "Supply"], ["Main Bazaar Abbottabad", "Fawara Chowk"]),
    "Bahawalpur": ("Punjab", ["Model Town A", "Satellite Town Bahawalpur", "Shahdara Bahawalpur"],
        ["Farid Gate", "Circular Road Bahawalpur"]),
    "Sukkur": ("Sindh", ["Military Road", "Barrage Colony", "New Sukkur"], ["Ghanta Ghar Sukkur", "Frere Road"]),
    "Mardan": ("Khyber Pakhtunkhwa", ["Sheikh Maltoon Town", "Bagh-e-Iram"], ["Bank Road Mardan", "Mardan Cantt"]),
}

# Prefixes are invented brand-like words so that combining them with a suffix does not
# recreate a real organisation's name (e.g. no "Crescent Textiles" or "Indus Motors").
_BRANDS = ["Zarnab", "Kohsar", "Gulnar", "Tabeer", "Roshan", "Nayab", "Mehrban", "Alvand", "Baharan",
    "Durrnaz", "Falaknaz", "Gulrang", "Hamraz", "Iqtadar", "Kehkashan", "Laalzar", "Mahtab", "Nigarish",
    "Parwaz", "Qandeel", "Rangreza", "Sabzazar", "Tamanna", "Ufaq", "Wadi-e-Noor", "Yaqoot", "Zarposh",
    "Afreen", "Chamkeela", "Dilnoor", "Gauhar", "Jugnu", "Khushbakht", "Mehtab", "Naubahar", "Sitarzan"]

ORG_PARTS = {
    "company": (_BRANDS,
        ["Textiles", "Logistics", "Pharma", "Foods", "Technologies", "Solutions", "Traders", "Motors",
        "Builders", "Garments", "Chemicals", "Telecom", "Software House", "Marketing", "Exports",
        "Developers", "Securities", "Packaging", "Steel", "Industries", "Call Centre", "Bank branch"],
        ["", " (Pvt) Ltd", " Ltd", " Group", " & Co"]),
    "school": (_BRANDS,
        ["School", "Grammar School", "Public School", "Academy", "College for Women", "Girls High School",
        "Tuition Centre"], ["", " Campus 2", " Main Campus"]),
    "university": (_BRANDS,
        ["Institute of Technology", "University", "Institute of Management Sciences", "Medical College",
        "University of Engineering", "Women University"], [""]),
    "hospital": (_BRANDS, ["Hospital", "Clinic", "Medical Centre", "Diagnostic Centre"], [""]),
    "shop": (_BRANDS, ["Mobile Shop", "Cloth House", "Bakers", "General Store", "Electronics", "Boutique",
        "Pharmacy", "Salon", "Gym"], [""]),
}

JOB_ROLES = {
    "workplace": ["line manager", "team lead", "HR manager", "senior colleague", "client", "director",
        "supervisor", "office boy", "accounts head", "shift incharge", "factory foreman", "CEO"],
    "campus": ["professor", "lab instructor", "classmate", "senior student", "hostel warden",
        "university van driver", "thesis supervisor", "department chairman", "security guard"],
    "transport": ["rickshaw driver", "ride-hailing driver", "bus conductor", "fellow passenger",
        "van driver", "metro bus guard", "taxi driver"],
    "street/public": ["shopkeeper", "group of boys", "neighbour", "stranger on a bike", "street vendor",
        "mall security guard", "man at the bus stop"],
    "online": ["ex-fiance", "unknown account", "former classmate", "colleague", "cousin",
        "man she met on a matrimonial app", "follower"],
    "domestic": ["husband", "father-in-law", "brother-in-law", "cousin", "uncle", "stepfather",
        "landlord's son"],
    "other": ["doctor", "tuition teacher", "gym trainer", "landlord", "maulvi sahab", "tailor",
        "domestic worker agency owner", "lawyer"],
}


def _is_test(value: str) -> bool:
    return int(hashlib.sha1(value.encode()).hexdigest(), 16) % 5 == 0


def side(values: list[str], test: bool) -> list[str]:
    picked = [v for v in values if _is_test(v) == test]
    return picked or values  # tiny pools keep at least something


class Pools:
    """Draws identifier values for one record, from the train or test side."""

    def __init__(self, rng: random.Random, test: bool):
        self.rng = rng
        self.test = test
        self.female = side(FEMALE, test)
        self.male = side(MALE, test)
        self.surnames = side(SURNAMES, test)

    def person(self, gender: str | None = None) -> str:
        g = gender or self.rng.choice("fm")
        first = self.rng.choice(self.female if g == "f" else self.male)
        if self.rng.random() < 0.25:
            return first  # first name only is very common in real reports
        return f"{first} {self.rng.choice(self.surnames)}"

    def city(self) -> str:
        weights = [6, 6, 4, 3, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1]
        return self.rng.choices(list(CITIES), weights=weights)[0]

    def location(self, city: str) -> str:
        _, areas, landmarks = CITIES[city]
        pool = side(areas + landmarks, self.test)
        return self.rng.choice(pool)

    def org(self, kind: str) -> str:
        a, b, c = ORG_PARTS[kind]
        while True:
            name = f"{self.rng.choice(a)} {self.rng.choice(b)}{self.rng.choice(c)}"
            if _is_test(name) == self.test:
                return name

    def phone(self) -> str:
        net = self.rng.choice(["300", "301", "302", "303", "306", "311", "312", "315", "321", "322", "331",
            "333", "334", "336", "340", "342", "345", "346"])
        rest = "".join(self.rng.choices(string.digits, k=7))
        fmt = self.rng.choice(["0{n}-{r}", "0{n} {r}", "0{n}{r}", "+92 {n} {r}", "+92{n}{r}", "0{n}-{a} {b}"])
        return fmt.format(n=net, r=rest, a=rest[:3], b=rest[3:])

    def cnic(self) -> str:
        d = "".join(self.rng.choices(string.digits, k=13))
        return f"{d[:5]}-{d[5:12]}-{d[12]}" if self.rng.random() < 0.8 else d

    def email(self, name: str) -> str:
        base = name.lower().replace(" ", self.rng.choice([".", "_", ""]))
        if self.rng.random() < 0.6:
            base += str(self.rng.randint(1, 999))
        return f"{base}@{self.rng.choice(['gmail.com', 'yahoo.com', 'hotmail.com', 'outlook.com'])}"

    def handle(self, name: str) -> str:
        first = name.split()[0].lower()
        style = self.rng.choice(["@{f}_{n}", "@{f}.{s}", "@the_{f}{n}", "@{f}{n}official", "@{s}_{f}"])
        return style.format(f=first, s=self.rng.choice(self.surnames).lower(), n=self.rng.randint(1, 99))

    def vehicle(self) -> str:
        prefix = self.rng.choice(["LEA", "LEB", "LEC", "LED", "LEF", "BKA", "BKB", "ICT", "RIM", "KPK", "FDA", "MNA"])
        return self.rng.choice([f"{prefix}-{self.rng.randint(100, 9999)}", f"{prefix} {self.rng.randint(10, 99)}-{self.rng.randint(1000, 9999)}"])

    def id_number(self) -> str:
        kind = self.rng.choice(["emp", "roll", "fir", "acct"])
        if kind == "emp":
            return f"EMP-{self.rng.randint(1000, 99999)}"
        if kind == "roll":
            return f"{self.rng.choice(['BSCS', 'BBA', 'MBBS', 'BSEE', 'FA'])}-{self.rng.randint(18, 25)}-{self.rng.randint(1, 250):03d}"
        if kind == "fir":
            return f"FIR No. {self.rng.randint(10, 999)}/{self.rng.choice(['23', '24', '25', '26'])}"
        return "".join(self.rng.choices(string.digits, k=self.rng.choice([10, 14, 16])))

    def date(self) -> str:
        day = self.rng.randint(1, 28)
        month = self.rng.choice(["January", "February", "March", "April", "May", "June", "July", "August",
            "September", "October", "November", "December"])
        year = self.rng.choice([2023, 2024, 2025, 2026])
        return self.rng.choice([f"{day} {month} {year}", f"{day}/{self.rng.randint(1, 12)}/{year}", f"{month} {day}"])
