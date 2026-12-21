# Local Baseline (TF-IDF + LogReg) — Failure Cases

Total failures: **34 / 40** (confidence threshold = `0.45`)

| ID | Bucket | Input | Expected (Type / Amt / Cat / Rev) | Predicted (Type / Amt / Cat / Conf / Rev) | Mismatch |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | clean_english | Paid 750 for lunch at the canteen | expense / 750 / Food & Drinks / False | expense / 750.0 / Food & Drinks / 0.21 / True | needs_review |
| 2 | clean_english | Filled up my car with 3000 worth of fuel | expense / 3000 / Transport & Fuel / False | expense / 3000.0 / Transport & Fuel / 0.15 / True | needs_review |
| 3 | clean_english | Paid 1400 for internet subscription this month | expense / 1400 / Bills & Utilities / False | expense / 1400.0 / Education / 0.11 / True | category, needs_review |
| 4 | clean_english | Bought apples and tomatoes for 820 | expense / 820 / Groceries / False | expense / 820.0 / Groceries / 0.13 / True | needs_review |
| 5 | clean_english | Received my monthly salary of 75000 today | income / 75000 / Salary / False | income / 75000.0 / Salary / 0.35 / True | needs_review |
| 6 | clean_english | Earned 18000 from a freelance writing task | income / 18000 / Freelance / False | income / 18000.0 / Other Income / 0.11 / True | category, needs_review |
| 7 | roman_urdu | Doston ke sath chai paratha kiya 450 ka | expense / 450 / Food & Drinks / False | expense / 450.0 / Food & Drinks / 0.22 / True | needs_review |
| 8 | roman_urdu | Bike mein petrol dalwaya 900 ka | expense / 900 / Transport & Fuel / False | expense / 900.0 / Transport & Fuel / 0.16 / True | needs_review |
| 9 | roman_urdu | Bijli ka bill jama karwaya 6400 | expense / 6400 / Bills & Utilities / False | expense / 6400.0 / Bills & Utilities / 0.26 / True | needs_review |
| 10 | roman_urdu | Ghar ke liye aata aur chawal liye 2600 ke | expense / 2600 / Groceries / False | income / 2600.0 / Allowance / 0.11 / True | type, category, needs_review |
| 11 | roman_urdu | Sardi ke liye nayi sweater li 2900 ki | expense / 2900 / Shopping / False | expense / 2900.0 / Shopping / 0.13 / True | needs_review |
| 12 | roman_urdu | Bukhar ke liye doctor se checkup karwaya 1200 | expense / 1200 / Health / False | expense / 1200.0 / Health / 0.21 / True | needs_review |
| 13 | roman_urdu | Ami ne mahinay ka kharcha diya 7000 | income / 7000 / Allowance / False | income / 7000.0 / Allowance / 0.22 / True | needs_review |
| 14 | roman_urdu | Dukan ki sham ki kamai hui 21500 | income / 21500 / Business / False | income / 21500.0 / Business / 0.16 / True | needs_review |
| 15 | urdu_script | دوستوں کے ساتھ چائے اور سموسے کھائے 500 روپے | expense / 500 / Food & Drinks / False | expense / 500.0 / Other Expense / 0.12 / True | category, needs_review |
| 16 | urdu_script | رکشے کا کرایہ دیا 300 روپے | expense / 300 / Transport & Fuel / False | expense / 300.0 / Transport & Fuel / 0.11 / True | needs_review |
| 17 | urdu_script | انٹرنیٹ کا ماہانہ بل 2500 روپے ادا کیا | expense / 2500 / Bills & Utilities / False | expense / 2500.0 / Bills & Utilities / 0.16 / True | needs_review |
| 18 | urdu_script | گھر کے لیے آٹا اور تیل خریدا 3600 روپے کا | expense / 3600 / Groceries / False | expense / 3600.0 / Bills & Utilities / 0.10 / True | category, needs_review |
| 19 | urdu_script | کالج کی فیس 12000 روپے جمع کروائی | expense / 12000 / Education / False | income / 12000.0 / Freelance / 0.09 / True | type, category, needs_review |
| 20 | urdu_script | کلائنٹ سے فری لانس کام کے 22000 روپے ملے | income / 22000 / Freelance / False | income / 22000.0 / Freelance / 0.11 / True | needs_review |
| 21 | code_switched | Aaj Uber pe 650 lagay university jaatay hue | expense / 650 / Transport & Fuel / False | expense / 650.0 / Education / 0.10 / True | category, needs_review |
| 22 | code_switched | Client ne freelance project ke 25000 bhej diye | income / 25000 / Freelance / False | income / 25000.0 / Freelance / 0.20 / True | needs_review |
| 23 | code_switched | Pharmacy se vitamins aur painkiller liye 1150 ke | expense / 1150 / Health / False | expense / 1150.0 / Health / 0.11 / True | needs_review |
| 24 | code_switched | Assignment print aur spiral binding karwayi 340 ki | expense / 340 / Education / False | expense / 340.0 / Education / 0.20 / True | needs_review |
| 25 | code_switched | Weekend pe cinema movie dekhi 1600 ki | expense / 1600 / Entertainment / False | expense / 1600.0 / Entertainment / 0.15 / True | needs_review |
| 26 | code_switched | Online store se wireless mouse order kiya 2300 | expense / 2300 / Shopping / False | expense / 2300.0 / Shopping / 0.15 / True | needs_review |
| 27 | code_switched | Monthly job salary account mein transfer hui 58000 | income / 58000 / Salary / False | income / 58000.0 / Salary / 0.32 / True | needs_review |
| 28 | code_switched | Haircut aur beard trim karwaya salon se 550 | expense / 550 / Other Expense / False | expense / 550.0 / Other Expense / 0.13 / True | needs_review |
| 29 | number_edge_cases | Panch sau ki biryani khayi | expense / 500 / Food & Drinks / False | expense / None / Food & Drinks / 0.19 / True | amount, needs_review |
| 30 | number_edge_cases | Dhai hazar ka bijli ka bill diya | expense / 2500 / Bills & Utilities / False | expense / None / Bills & Utilities / 0.21 / True | amount, needs_review |
| 31 | number_edge_cases | Uber ride ke 1.5k lagay airport tak | expense / 1500 / Transport & Fuel / False | expense / 1.5 / Transport & Fuel / 0.11 / True | amount, needs_review |
| 32 | number_edge_cases | Ek lakh rupay ki business sale hui aaj | income / 100000 / Business / False | income / None / Business / 0.14 / True | amount, needs_review |
| 33 | number_edge_cases | Dedh hazar ki dawai li clinic se | expense / 1500 / Health / False | expense / None / Health / 0.17 / True | amount, needs_review |
| 34 | number_edge_cases | Bank account pe Rs. 450/- ka munafa mila | income / 450 / Other Income / False | income / 450.0 / Other Income / 0.12 / True | needs_review |
