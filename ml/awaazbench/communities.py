"""Fictional community catalogue for the matching task, with rule-based graded relevance.

Each community has a free-text description (what the matcher sees, like Community.description in the
backend) plus structured facts used only to compute gold relevance:
- types: harassment types it works on ("*" = all);
- regions: cities, provinces, "PK" (national) or "GLOBAL";
- services: what it offers; "emergency" groups suit immediate danger.

Relevance of a case to a community:
  2 = works on the case's type AND covers the case's city or province (or is national, PK);
  1 = works on the type but only globally, or is a local all-types group in the case's region;
  0 = otherwise.
"""

from dataclasses import dataclass

from .pools import CITIES


@dataclass(frozen=True)
class Community:
    id: str
    name: str
    description: str
    types: tuple[str, ...]
    regions: tuple[str, ...]
    services: tuple[str, ...] = ()


C = Community
CATALOGUE: list[Community] = [
    C("c01", "Dastak Workplace Rights Forum", "Supports women facing harassment at work in Lahore and across Punjab: "
      "help filing complaints with inquiry committees under the workplace harassment law, and follow-up with employers.",
      ("workplace",), ("Punjab",), ("legal", "advocacy")),
    C("c02", "Karachi Working Women Collective", "A Karachi network of women professionals that accompanies survivors of "
      "office and factory harassment, from first complaint to the provincial ombudsperson.", ("workplace",), ("Karachi",),
      ("advocacy", "peer support")),
    C("c03", "Hamraah Commuter Safety Network", "Volunteers who document harassment on buses, rickshaws, ride-hailing and the "
      "metro in Lahore, and push transport operators and police to act.", ("transport",), ("Lahore",), ("advocacy",)),
    C("c04", "Safar-e-Mehfooz Karachi", "Campaigns for safe public transport in Karachi: Green Line, Peoples Bus, rickshaws "
      "and online taxis. Takes reports from commuters and escalates to operators.", ("transport",), ("Karachi",),
      ("advocacy",)),
    C("c05", "Twin Cities Safe Ride Alliance", "Commuter safety group for Islamabad and Rawalpindi covering the metro bus, "
      "vans and ride-hailing apps.", ("transport",), ("Islamabad", "Rawalpindi"), ("advocacy",)),
    C("c06", "Digital Hifazat Helpdesk", "Nationwide helpdesk for online harassment, blackmail with images, fake profiles and "
      "cyberstalking. Helps preserve evidence and file complaints with the cybercrime wing.", ("online",), ("PK",),
      ("legal", "digital security")),
    C("c07", "Screen Safe Sisters", "Peer support for young women targeted on Instagram, WhatsApp and TikTok, with "
      "account-safety guidance in Urdu and English.", ("online",), ("GLOBAL",), ("peer support", "digital security")),
    C("c08", "Campus Awaz Student Network", "Student volunteers at universities in Punjab who help classmates report "
      "harassment by teachers, staff and students to university committees.", ("campus",), ("Punjab",), ("advocacy",)),
    C("c09", "Sindh Campus Safety Circle", "Supports students at colleges and universities in Karachi, Hyderabad and Sukkur "
      "facing harassment by faculty or hostel staff.", ("campus",), ("Sindh",), ("advocacy", "peer support")),
    C("c10", "Margalla Students Against Harassment", "An Islamabad and Rawalpindi student group that runs anonymous reporting "
      "for campuses and hostels.", ("campus",), ("Islamabad", "Rawalpindi"), ("advocacy",)),
    C("c11", "Panah Domestic Violence Shelter Lahore", "Emergency shelter, safe transport and legal aid for women escaping "
      "abuse at home in Lahore. Reachable day and night.", ("domestic",), ("Lahore",), ("shelter", "legal", "emergency")),
    C("c12", "Ghar Mein Aman Karachi", "Helps women facing violence from husbands or in-laws in Karachi: shelter referrals, "
      "protection orders and counselling.", ("domestic",), ("Karachi",), ("shelter", "legal", "emergency")),
    C("c13", "Khyber Women's Refuge", "Shelter and legal support in Peshawar and across Khyber Pakhtunkhwa for women facing "
      "family and domestic violence.", ("domestic",), ("Khyber Pakhtunkhwa",), ("shelter", "legal", "emergency")),
    C("c14", "Balochistan Women's Aid", "Quetta based legal aid and safe referrals for women facing domestic abuse and family "
      "pressure.", ("domestic",), ("Balochistan",), ("legal", "shelter")),
    C("c15", "Street Watch Lahore", "Neighbourhood volunteers mapping eve-teasing, stalking and harassment in markets, streets "
      "and parks of Lahore.", ("street/public",), ("Lahore",), ("advocacy",)),
    C("c16", "Bazaar Mein Izzat", "A Karachi campaign against harassment in markets, malls and public spaces; works with "
      "traders' associations.", ("street/public",), ("Karachi",), ("advocacy",)),
    C("c17", "Peshawar Public Spaces Initiative", "Documents harassment of women in Peshawar's bazaars and streets and lobbies "
      "local police.", ("street/public",), ("Peshawar",), ("advocacy",)),
    C("c18", "Rehnuma Legal Aid Society", "Free lawyers for survivors of any kind of harassment across Pakistan: complaints, "
      "FIRs, court cases and protection orders.", ("*",), ("PK",), ("legal",)),
    C("c19", "Sukoon Counselling Line", "Free trauma counselling in Urdu, Punjabi, Sindhi and English for survivors of "
      "harassment and abuse, by phone and online.", ("*",), ("GLOBAL",), ("counselling",)),
    C("c20", "Multan Women's Rights Forum", "Southern Punjab group supporting women in Multan and Bahawalpur facing harassment "
      "at home, work or in public.", ("*",), ("Multan", "Bahawalpur"), ("advocacy", "legal")),
    C("c21", "Faisalabad Mazdoor Khawateen Union", "Organises women textile and factory workers in Faisalabad against harassment "
      "by supervisors and contractors.", ("workplace",), ("Faisalabad",), ("advocacy",)),
    C("c22", "Hyderabad Women's Action Group", "Hyderabad and interior Sindh group helping women report harassment of any "
      "kind and follow up with police.", ("*",), ("Hyderabad", "Sukkur"), ("advocacy",)),
    C("c23", "Quetta Rights Collective", "Supports women in Quetta facing harassment at work, on campus and in public places.",
      ("workplace", "campus", "street/public"), ("Quetta",), ("advocacy",)),
    C("c24", "Pakhtunkhwa Digital Rights Desk", "Online harassment and image-based abuse support for women in Khyber "
      "Pakhtunkhwa, in Pashto and Urdu.", ("online",), ("Khyber Pakhtunkhwa",), ("digital security",)),
    C("c25", "Health Workers Safety Network", "Supports nurses, lady health workers and doctors harassed by colleagues, "
      "patients or attendants in hospitals and clinics.", ("workplace", "other"), ("PK",), ("advocacy", "peer support")),
    C("c26", "Domestic Workers Protection Front", "Helps women employed as domestic workers who face abuse by employers or "
      "agency owners.", ("other", "domestic"), ("Punjab", "ICT"), ("legal", "advocacy")),
    C("c27", "Tuition and Coaching Safety Watch", "Takes reports about tutors, coaching centres and private academies, and "
      "warns parents.", ("other", "campus"), ("PK",), ("advocacy",)),
    C("c28", "Islamabad Survivors Circle", "A peer support group in Islamabad and Rawalpindi for women who have faced any kind "
      "of harassment.", ("*",), ("Islamabad", "Rawalpindi"), ("peer support",)),
    C("c29", "Global Survivors Voice", "An international online community amplifying survivor stories and pressuring "
      "institutions to respond.", ("*",), ("GLOBAL",), ("advocacy",)),
    C("c30", "Karachi Rapid Response Volunteers", "Volunteers in Karachi who respond quickly when a woman is in immediate "
      "danger: they call police, go to the location and arrange a safe place.", ("*",), ("Karachi",), ("emergency",)),
    C("c31", "Lahore Night Response Team", "Emergency support in Lahore for women in danger right now: rapid contact with "
      "police and safe transport.", ("*",), ("Lahore",), ("emergency",)),
    C("c32", "Gujranwala Sialkot Women's Desk", "Local group for Gujranwala and Sialkot helping women report harassment and "
      "find lawyers.", ("*",), ("Gujranwala", "Sialkot"), ("legal", "advocacy")),
    C("c33", "Ride Hailing Riders Union", "Represents women riders and drivers on ride-hailing apps across Pakistan and "
      "escalates harassment cases to the companies.", ("transport",), ("PK",), ("advocacy",)),
    C("c34", "Matrimonial and Dating Scams Watch", "Helps women deceived or harassed by men met on matrimonial and dating apps, "
      "including blackmail.", ("online",), ("GLOBAL",), ("digital security",)),
    C("c35", "Hostel Residents Safety Forum", "For women living in private and university hostels who face harassment by "
      "wardens, staff or landlords.", ("campus", "other"), ("PK",), ("advocacy",)),
    C("c36", "Abbottabad Mardan Women's Network", "Northern Khyber Pakhtunkhwa network supporting women in Abbottabad and "
      "Mardan facing harassment of any kind.", ("*",), ("Abbottabad", "Mardan"), ("advocacy",)),
    C("c37", "Factory Floor Justice Sindh", "Supports women garment and factory workers in Karachi's industrial areas and "
      "Hyderabad.", ("workplace",), ("Karachi", "Hyderabad"), ("advocacy", "legal")),
    C("c38", "Public Sector Women Employees Association", "Women employees of government departments across Pakistan facing "
      "harassment by officers or colleagues.", ("workplace",), ("PK",), ("advocacy",)),
    C("c39", "School Girls Safety Initiative", "Works with schools in Punjab and Islamabad on harassment of schoolgirls by "
      "teachers, van drivers and staff.", ("campus", "transport"), ("Punjab", "ICT"), ("advocacy",)),
    C("c40", "Family Court Support Network", "Lawyers and paralegals helping women in family disputes, abuse by husbands or "
      "in-laws, and custody cases across Pakistan.", ("domestic",), ("PK",), ("legal",)),
]

PROVINCE = {city: prov for city, (prov, _, _) in CITIES.items()}


def relevance(case_type: str | None, city: str | None, urgency: str | None, com: Community) -> int:
    type_ok = "*" in com.types or (case_type in com.types)
    if not type_ok:
        return 0
    prov = PROVINCE.get(city or "")
    local = city in com.regions or prov in com.regions
    national = "PK" in com.regions
    if "emergency" in com.services and com.types == ("*",):
        # rapid-response teams only suit cases in immediate danger in their city
        return 2 if urgency == "immediate" and local else 0
    if com.types == ("*",):  # generalists are relevant but never the best match
        return 1 if local or national or "GLOBAL" in com.regions else 0
    if local or national:
        return 2
    return 1 if "GLOBAL" in com.regions else 0


def matcher_text(com: Community) -> str:
    """Same format the backend embeds: name. description"""
    return f"{com.name}. {com.description}"
