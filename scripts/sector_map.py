"""Everyday sectors, worked out from a company's SEC industry code (SIC).

This is the site's OWN grouping, not an SEC or stock-index classification. It looks only at the code's official
description, never at a company, so it works for any company. The first matching line wins; a code that
matches no line, and codes that do not describe a business (blank checks, foreign governments, …), are "Other".
"""
from __future__ import annotations

# Not to be confused with docs/data/sectors.json (scripts/sectors.py): that file holds medians per SEC industry code.

TECH = "Technology"
MEDIA = "Communications & media"
HEALTH = "Health care"
FIN = "Banks, insurance & finance"
ESTATE = "Real estate"
ENERGY = "Energy"
UTIL = "Utilities"
MAT = "Materials"
IND = "Industry, transport & business services"
GOODS = "Consumer products"
SHOPS = "Shops, leisure & consumer services"
OTHER = "Other"
SECTORS = [TECH, MEDIA, HEALTH, FIN, ESTATE, ENERGY, UTIL, MAT, IND, GOODS, SHOPS, OTHER]  # order on the site

RULES: list[tuple[int, int, str]] = [
    (100, 999, GOODS),        # farming, forestry, fishing
    (1000, 1099, MAT),        # metal mining
    (1220, 1221, ENERGY), (1311, 1389, ENERGY),
    (1400, 1499, MAT),        # stone, sand, other minerals
    (1500, 1799, IND),        # construction, home builders
    (2000, 2399, GOODS),      # food, drink, tobacco, textiles, clothing
    (2451, 2452, IND),        # mobile / prefabricated homes
    (2400, 2499, MAT),        # wood
    (2510, 2519, GOODS), (2520, 2599, IND),          # household / office furniture
    (2600, 2699, MAT),        # paper
    (2700, 2749, MEDIA), (2771, 2771, GOODS), (2750, 2799, IND),  # publishing / greeting cards / printing
    (2833, 2836, HEALTH), (2840, 2844, GOODS),       # medicines / soap and cosmetics
    (2800, 2899, MAT),        # other chemicals
    (2950, 2959, MAT),        # paving and roofing
    (2900, 2999, ENERGY),     # oil refining
    (3011, 3021, GOODS), (3000, 3099, MAT),          # tyres, rubber footwear / plastics
    (3100, 3199, GOODS),      # leather, shoes
    (3200, 3399, MAT), (3411, 3412, MAT),            # glass, cement, metals, packaging
    (3533, 3533, ENERGY),     # oil and gas machinery
    (3524, 3524, GOODS),      # garden equipment
    (3570, 3579, TECH),       # computers
    (3630, 3639, GOODS), (3651, 3651, GOODS), (3652, 3652, MEDIA),  # household appliances, TVs and audio / records
    (3661, 3679, TECH), (3695, 3695, TECH),          # communications equipment, chips, components
    (3711, 3711, GOODS), (3714, 3714, GOODS), (3716, 3716, GOODS), (3751, 3751, GOODS),  # cars, parts, motorcycles
    (3821, 3821, HEALTH), (3826, 3826, HEALTH), (3841, 3851, HEALTH),      # laboratory and medical instruments
    (3990, 3999, IND),        # miscellaneous manufacturing
    (3861, 3989, GOODS),      # photo, watches, jewellery, toys, sports goods
    (3400, 3899, IND),        # other machinery, metal products, electrical, aircraft, instruments
    (4610, 4619, ENERGY), (4922, 4922, ENERGY),      # oil and gas pipelines
    (4000, 4799, IND),        # transport
    (4800, 4899, MEDIA),      # phone, TV, radio, cable
    (4950, 4959, IND),        # waste
    (4900, 4999, UTIL),
    (5045, 5045, TECH), (5065, 5065, TECH), (5047, 5047, HEALTH), (5122, 5122, HEALTH),  # wholesalers by product
    (5050, 5051, MAT), (5160, 5160, MAT), (5171, 5172, ENERGY),
    (5010, 5020, GOODS), (5064, 5064, GOODS), (5094, 5094, GOODS), (5130, 5159, GOODS), (5180, 5199, GOODS),
    (5000, 5199, IND),
    (5200, 5999, SHOPS),
    (6324, 6324, HEALTH),     # hospital and medical service plans
    (6000, 6499, FIN),
    (6500, 6599, ESTATE), (6798, 6798, ESTATE),
    (6770, 6770, OTHER),      # blank checks (shell companies looking for a business)
    (6792, 6792, ENERGY), (6794, 6794, IND), (6795, 6795, MAT),   # oil royalties, patents, mineral royalties
    (6700, 6799, FIN),
    (7000, 7299, SHOPS),      # hotels, personal services
    (7310, 7311, MEDIA), (7331, 7331, MEDIA),        # advertising
    (7320, 7329, FIN),        # credit reporting and collection
    (7370, 7377, TECH),       # software, data processing
    (7300, 7399, IND),        # other business services
    (7500, 7599, SHOPS), (7600, 7699, IND),
    (7800, 7899, MEDIA),      # films, cinemas
    (7900, 7999, SHOPS),      # amusement, sports clubs, casinos
    (8000, 8099, HEALTH), (8731, 8731, HEALTH),
    (8200, 8399, SHOPS), (8600, 8699, SHOPS),        # education, child care, memberships
    (8100, 8199, IND), (8700, 8799, IND), (8900, 8999, IND),
]


def sector_of(sic) -> str:
    """Sector for an SEC industry code ("3674", 3674, "0100", None, "")."""
    try:
        code = int(sic)
    except (TypeError, ValueError):
        return OTHER
    return next((name for lo, hi, name in RULES if lo <= code <= hi), OTHER)
