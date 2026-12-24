"""Thirty messy addresses of our own, none from the sample chats.

(message, house or flat, landmark, pincode). Written before the reader was changed for them.
"""

import pytest

from app.privacy.address import read

MESSY = [
    # English
    ("The address is incorrect, it's 7/3 Lotus Apartments, MG Road, near City Hospital, 411004",
     "7/3 Lotus Apartments, MG Road", "City Hospital", "411004"),
    ("House number was missing. C-42, Rose Enclave, opposite Axis Bank, pin code 122001",
     "C-42, Rose Enclave", "opposite Axis Bank", "122001"),
    ("new address: 18 Hill View Road behind Ganesh Mandir 400076",
     "18 Hill View Road", "behind Ganesh Mandir", "400076"),
    ("correct address is Flat 9B Silver Heights near the bus depot pincode 560 076",
     "Flat 9B Silver Heights", "the bus depot", "560076"),
    ("Address is wrong!! Door no 45, 3rd Cross, Indira Nagar. landmark: Apollo Pharmacy. 600041",
     "Door no 45, 3rd Cross, Indira Nagar", "Apollo Pharmacy", "600041"),
    ("flat no 12 tower B green valley society next to DMart 201301",
     "flat no 12 tower B green valley society", "next to DMart", "201301"),
    ("Full address - A/104, Sai Residency, Baner Road, City Mall ke paas, 411045",
     "A/104, Sai Residency, Baner Road", "City Mall", "411045"),
    ("Plot 22, Sector 5, Vashi, near to Inorbit Mall, 400703, please deliver tomorrow",
     "Plot 22, Sector 5, Vashi", "Inorbit Mall", "400703"),
    # Hinglish
    ("Address galat likha hai, sahi address hai H.No 221, Model Town, Gurudwara ke paas, pin 141002",
     "H.No 221, Model Town", "Gurudwara", "141002"),
    ("flat ka number missing hai. Flat 5 Krishna Towers Shiv Mandir ke pas 302017",
     "Flat 5 Krishna Towers", "Shiv Mandir", "302017"),
    ("Makan number nahi tha. 56 Gandhi Nagar, petrol pump ke saamne, 380009",
     "56 Gandhi Nagar", "opposite petrol pump", "380009"),
    ("adress galat h. B-9 Ashok Vihar, water tank ke peeche, 110052",
     "B-9 Ashok Vihar", "behind water tank", "110052"),
    ("ghar no 14/2, Nehru Colony, SBI bank ke nazdeek, pincod 121001",
     "ghar no 14/2, Nehru Colony", "SBI bank", "121001"),
    ("Pata galat hai. D-301 Palm Residency, Wakad chowk ke paas, pin code 411057 hai",
     "D-301 Palm Residency", "Wakad chowk", "411057"),
    ("naya address hai 8 Park Street, Metro gate 2 ke paas, 700016, kal bhej dena",
     "8 Park Street", "Metro gate 2", "700016"),
    # Hindi
    ("पता गलत है। मकान 12, गांधी नगर, शिव मंदिर के पास, पिनकोड 302015",
     "मकान 12, गांधी नगर", "शिव मंदिर", "302015"),
    ("घर का नंबर छूट गया था। B-45, Saket Nagar, पानी की टंकी के पास, पिन कोड ४६२०२४",
     "B-45, Saket Nagar", "पानी की टंकी", "462024"),
    ("सही पता है फ्लैट ३०४, सनराइज टावर, स्टेशन के सामने, 400601",
     "फ्लैट 304, सनराइज टावर", "opposite स्टेशन", "400601"),
    ("पता ग़लत है, 27 Civil Lines, बड़े डाकघर के पीछे, पिन २०८००१",
     "27 Civil Lines", "behind बड़े डाकघर", "208001"),
    ("मकान नंबर 9, राम कॉलोनी, सरकारी स्कूल के पास, पिनकोड: 226016 है",
     "मकान नंबर 9, राम कॉलोनी", "सरकारी स्कूल", "226016"),
    ("पता बदल गया है। Flat 2A, Ganga Apartments, Boring Road के पास, 800001",
     "Flat 2A, Ganga Apartments", "Boring Road", "800001"),
    ("नया पता: 101, Shastri Nagar, अस्पताल के नज़दीक, पिनकोड 342003",
     "101, Shastri Nagar", "अस्पताल", "342003"),
    # Tamil
    ("முகவரி தவறு. கதவு எண் 14, காந்தி நகர், பேருந்து நிலையம் அருகில், பின்கோடு 625001",
     "கதவு எண் 14, காந்தி நகர்", "பேருந்து நிலையம்", "625001"),
    ("வீட்டு எண் விடுபட்டது. 5/21, Anna Nagar, Apollo மருத்துவமனை அருகே, பின் கோடு 600040",
     "5/21, Anna Nagar", "Apollo மருத்துவமனை", "600040"),
    ("சரியான முகவரி: Flat 7, Lake View Apartments, கோவில் பக்கத்தில், 641002",
     "Flat 7, Lake View Apartments", "கோவில்", "641002"),
    ("புதிய முகவரி B-12, Periyar Street, பள்ளி எதிரில், பின்கோடு ௬௨௦௦௦௧",
     "B-12, Periyar Street", "opposite பள்ளி", "620001"),
    ("முகவரி தவறு 33 Nehru Road, தபால் நிலையம் பின்னால், 636007",
     "33 Nehru Road", "behind தபால் நிலையம்", "636007"),
    ("No 8, Kamarajar Salai, SBI ATM கிட்ட, பின்கோடு 625020 நாளைக்கு அனுப்புங்க",
     "No 8, Kamarajar Salai", "SBI ATM", "625020"),
    # short pincodes and missing parts
    ("The address is wrong. It is 4 Temple Street, near Clock Tower, 57002",
     "4 Temple Street", "Clock Tower", None),
    ("पता गलत है। 15 Tilak Marg, पुराने किले के पास", "15 Tilak Marg", "पुराने किले", None),
]


@pytest.mark.parametrize("text, house, landmark, pincode", MESSY,
                         ids=[str(n) for n in range(1, len(MESSY) + 1)])
def test_messy_address(text, house, landmark, pincode):
    found = read(text, expecting=True)
    assert (found.house, found.landmark, found.pincode) == (house, landmark, pincode)
