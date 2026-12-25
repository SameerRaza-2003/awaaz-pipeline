"""Synthetic cases for the abuse safeguards. Every person, place and event is invented."""

# (summary A, summary B): the same event told twice, as a repeated or reworded submission would be.
SAME = [
    ("Her manager at a textile company in Lahore made comments about her body and touched her shoulder in the store room in March.",
     "In March, at a Lahore textile firm, the complainant's manager remarked on her body and put his hand on her shoulder in the storeroom."),
    ("Two men followed her through F-9 park at about 9 pm, changing route whenever she did, until she ran.",
     "While walking in F-9 park around nine at night she was followed by two men who kept following when she changed direction. She had to run away."),
    ("A stranger filmed her on his phone at a metro bus stop and stared at her for the whole ride.",
     "At the metro stop an unknown man recorded video of her with his mobile, then kept staring at her on the bus."),
    ("Her statistics professor comments on her body in class every week and asked her to meet him alone about her grades.",
     "A professor who teaches her statistics makes remarks about her body during lectures weekly and told her to see him privately regarding marks."),
    ("Someone created a fake Instagram account with her photos and is messaging her relatives.",
     "A fake Instagram profile using her pictures has been made and the person behind it is sending messages to her family."),
    ("A rickshaw driver took a wrong route, locked the door and touched her leg before she jumped out.",
     "The rickshaw driver went off route and touched her leg; she jumped out of the rickshaw to escape."),
    ("Mera boss office mein mujhe akele bulata hai aur ghalat baatein karta hai, teen mahine se.",
     "For three months her boss has been calling her in alone at the office and saying inappropriate things to her."),
    ("Her brother-in-law enters her room at night and threatens to have her thrown out if she tells anyone.",
     "Her husband's brother comes into her room at night. He threatens that she will be thrown out of the house if she speaks."),
]

# (summary A, summary B): different events that look alike (same kind of place, often the same kind of conduct).
DIFFERENT = [
    ("Her manager at a textile company in Lahore made comments about her body and touched her shoulder in the store room in March.",
     "A senior colleague at a bank in Lahore keeps sending her messages at night asking her to dinner and threatens her promotion."),
    ("Two men followed her through F-9 park at about 9 pm, changing route whenever she did, until she ran.",
     "A man on a motorcycle followed her from the market to her street and shouted at her in the afternoon."),
    ("A stranger filmed her on his phone at a metro bus stop and stared at her for the whole ride.",
     "On a crowded metro bus a passenger pressed against her repeatedly and laughed when she objected."),
    ("Her statistics professor comments on her body in class every week and asked her to meet him alone about her grades.",
     "A senior student follows her around campus and sends her friends messages about her."),
    ("Someone created a fake Instagram account with her photos and is messaging her relatives.",
     "Her former fiance is threatening to leak private pictures on WhatsApp unless she pays him."),
    ("A rickshaw driver took a wrong route, locked the door and touched her leg before she jumped out.",
     "A ride-hailing driver kept calling her after the trip and waited outside her office the next day."),
    ("Her boss calls her in alone at the office and says inappropriate things to her, for three months.",
     "Her supervisor at a hospital touched her during a night shift this week; a nurse saw it."),
    ("Her brother-in-law enters her room at night and threatens to have her thrown out if she tells anyone.",
     "Her cousin keeps sending her inappropriate messages and threatens to tell her family lies."),
    ("Her manager at a textile company made comments about her body and touched her shoulder in the store room.",
     "Her manager at a software company comments on her clothes in meetings and touched her back at the office party."),
    ("Two men followed her through F-9 park at about 9 pm until she ran.",
     "A group of boys on bicycles in F-9 park shouted at her and threw a bottle in the morning."),
]
