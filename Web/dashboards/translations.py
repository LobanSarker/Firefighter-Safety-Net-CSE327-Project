"""
English -> Bangla translations for the dashboards (the EN / বাং switch).

How it works
  * Templates write English and wrap it in {% t "..." %} (see templatetags/lang_tags.py).
    Numbers use {% num value %} so they show Bangla digits in Bangla mode.
  * In Bangla mode the tag looks the English text up in BANGLA below. Texts with no entry
    stay in English, so a missing translation never breaks a page.
  * JavaScript uses t("...") from app.js. Texts it needs must also be listed in JS_STRINGS,
    so only those are sent to the browser.
  * {placeholders} such as {n} are filled in after translating; keep them in the Bangla.

To add a text: wrap it in {% t %} (or t() in JS), then add "English": "বাংলা" here.
Names of people, sites and zones are user data and stay as they were typed.
"""

LANGUAGES = ("en", "bn")
DEFAULT_LANGUAGE = "en"

BANGLA_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def local_digits(value, lang):
    """Write the digits of `value` as Bangla digits in Bangla mode."""
    text = str(value)
    return text.translate(BANGLA_DIGITS) if lang == "bn" else text


def translate(text, lang):
    """Return the Bangla for `text` in Bangla mode; otherwise (or if unknown) the English."""
    if lang == "bn":
        return BANGLA.get(text, text)
    return text


def js_strings(lang):
    """The strings JavaScript needs, already translated (empty in English mode)."""
    if lang != "bn":
        return {}
    return {text: BANGLA[text] for text in JS_STRINGS if text in BANGLA}


BANGLA = {
    "+ Add material": "+ পদার্থ যোগ করুন",
    "+ Add site": "+ স্থাপনা যোগ করুন",
    "+6.1 °C / min": "+৬.১ °সে / মিনিট",
    "+9.8 °C / min": "+৯.৮ °সে / মিনিট",
    "2 days ago": "২ দিন আগে",
    "Active": "সক্রিয়",
    "Active alert": "সক্রিয় সতর্কতা",
    "Active incidents": "সক্রিয় ঘটনা",
    "AI: fire": "AI: আগুন",
    "All normal": "সব স্বাভাবিক",
    "All sites": "সব স্থাপনা",
    "Approve": "অনুমোদন দিন",
    "Assign": "টিম দিন",
    "Assign a team": "টিম নিযুক্ত করুন",
    "Assign team": "টিম দিন",
    "Assigned": "দায়িত্বে",
    "Assigned:": "দায়িত্বে:",
    "auto-escalated": "স্বয়ংক্রিয়ভাবে পাঠানো হয়েছে",
    "Available": "প্রস্তুত",
    "Camera + heat": "ক্যামেরা + হিট",
    "Camera + heat sensor": "ক্যামেরা + হিট সেন্সর",
    "Camera and heat agree, so this alert moves on by itself if you don't act in time.": "ক্যামেরা ও হিট সেন্সর দুটোই আগুন দেখছে, তাই সময়মতো ব্যবস্থা না নিলে এই সতর্কতা নিজেই এগিয়ে যাবে।",
    "Camera only": "শুধু ক্যামেরা",
    "Cameras": "ক্যামেরা",
    "cameras": "ক্যামেরা",
    "Cancel": "বাতিল",
    "Check documents before a premises or fire station can go live.": "স্থাপনা বা ফায়ার স্টেশন চালুর আগে কাগজপত্র যাচাই করুন।",
    "Coming soon": "শীঘ্রই আসছে",
    "Confirm fire": "আগুন নিশ্চিত করুন",
    "Confirm sounds the siren at the guard post and alerts the owner. If the guard doesn't cancel within 60 s, the nearest fire station is alerted.": "নিশ্চিত করলে গার্ড পোস্টে সাইরেন বাজবে এবং মালিককে জানানো হবে। গার্ড ৬০ সেকেন্ডের মধ্যে বাতিল না করলে নিকটতম ফায়ার স্টেশনকে জানানো হবে।",
    "Confirmed. Siren sent to the guard post and the owner has been alerted (demo).": "নিশ্চিত করা হয়েছে। গার্ড পোস্টে সাইরেন পাঠানো হয়েছে এবং মালিককে জানানো হয়েছে (ডেমো)।",
    "Corrosive": "ক্ষয়কারী",
    "CSE327 · GROUP 3": "CSE327 · গ্রুপ ৩",
    "Detection": "শনাক্তকরণ",
    "Disabled": "নিষ্ক্রিয়",
    "Dispatch board": "ডিসপ্যাচ বোর্ড",
    "Done (demo).": "সম্পন্ন (ডেমো)।",
    "Duty operator": "ডিউটি অপারেটর",
    "Each assigned team gets this site's hazard card on their phone.": "দায়িত্ব পাওয়া প্রতিটি টিম তাদের ফোনে এই স্থাপনার ঝুঁকি কার্ড পাবে।",
    "Each factor is rated 1 (low) to 3 (high). A total of {n}+ or fuel and hazard = 3 means a camera + heat sensor.": "প্রতিটি বিষয়ে ১ (কম) থেকে ৩ (বেশি) নম্বর দেওয়া হয়। মোট {n} বা তার বেশি হলে, অথবা জ্বালানি ও ঝুঁকি ৩ হলে, ক্যামেরা + হিট সেন্সর বসবে।",
    "Email or phone": "ইমেইল বা ফোন",
    "Explosive": "বিস্ফোরক",
    "False alarm": "মিথ্যা সতর্কতা",
    "Fire station": "ফায়ার স্টেশন",
    "Firefighter": "অগ্নিনির্বাপক",
    "Fire station officer": "ফায়ার স্টেশন অফিসার",
    "Flammable": "দাহ্য",
    "Frontend preview · roles switch from the sidebar until login is connected": "ফ্রন্টএন্ড প্রিভিউ · লগইন যুক্ত না হওয়া পর্যন্ত সাইডবার থেকে ভূমিকা বদলান",
    "Frontend preview — login is not connected to the backend yet.": "ফ্রন্টএন্ড প্রিভিউ — লগইন এখনও ব্যাকএন্ডের সাথে যুক্ত হয়নি।",
    "Fuel & hazard": "জ্বালানি ও ঝুঁকি",
    "guard post:": "গার্ড পোস্ট:",
    "Hazard class": "ঝুঁকির শ্রেণি",
    "Hazard profile": "ঝুঁকি প্রোফাইল",
    "hazardous materials recorded": "ঝুঁকিপূর্ণ পদার্থ নথিভুক্ত",
    "Heat only": "শুধু হিট",
    "Heat sensor only": "শুধু হিট সেন্সর",
    "Heat sensor only — check the nearest camera or ask the guard to check.": "শুধু হিট সেন্সর — নিকটতম ক্যামেরা দেখুন বা গার্ডকে দেখতে বলুন।",
    "Heat sensors": "হিট সেন্সর",
    "heat sensors": "হিট সেন্সর",
    "High": "উচ্চ",
    "Ignition": "আগুন লাগার ঝুঁকি",
    "Lalbagh Fire Station": "লালবাগ ফায়ার স্টেশন",
    "Live alert queue": "লাইভ সতর্কতা তালিকা",
    "Low": "নিম্ন",
    "Marked as a false alarm. The snapshot is saved as a training example (demo).": "মিথ্যা সতর্কতা হিসেবে চিহ্নিত। স্ন্যাপশটটি প্রশিক্ষণের উদাহরণ হিসেবে রাখা হয়েছে (ডেমো)।",
    "Marked as monitor. You'll be reminded if the temperature keeps rising (demo).": "নজরে রাখা হচ্ছে। তাপমাত্রা বাড়তে থাকলে আপনাকে মনে করিয়ে দেওয়া হবে (ডেমো)।",
    "Material": "পদার্থ",
    "Medium": "মাঝারি",
    "Monitor": "নজরে রাখুন",
    "My sites": "আমার স্থাপনা",
    "Name": "নাম",
    "No camera in this zone": "এই জোনে কোনো ক্যামেরা নেই",
    "No open alerts. All quiet.": "কোনো খোলা সতর্কতা নেই। সব শান্ত।",
    "No team assigned": "কোনো টিম নেই",
    "Now": "এখন",
    "Operator 1 · on shift": "অপারেটর ১ · দায়িত্বে",
    "Owner": "মালিক",
    "Owner / manager": "মালিক / ব্যবস্থাপক",
    "Owner · my sites": "মালিক · আমার স্থাপনা",
    "Oxidizer": "জারক",
    "Password": "পাসওয়ার্ড",
    "People": "মানুষ",
    "Placement": "যা বসবে",
    "Platform admin": "প্ল্যাটফর্ম অ্যাডমিন",
    "Premises": "স্থাপনা",
    "Preview a role": "একটি ভূমিকা দেখুন",
    "Quantity": "পরিমাণ",
    "Recently closed": "সম্প্রতি বন্ধ",
    "Reject": "বাতিল করুন",
    "Role": "ভূমিকা",
    "s": "সে",
    "Safety Control Room": "সেফটি কন্ট্রোল রুম",
    "Sample data": "নমুনা তথ্য",
    "School": "স্কুল",
    "Security guard": "নিরাপত্তারক্ষী",
    "Sent to firefighters with every escalation. Review it at least every 90 days.": "প্রতিটি সতর্কতার সাথে অগ্নিনির্বাপকদের কাছে পাঠানো হয়। অন্তত প্রতি ৯০ দিনে একবার পর্যালোচনা করুন।",
    "Severity": "তীব্রতা",
    "Sign in": "সাইন ইন",
    "simulated": "সিমুলেটেড",
    "Site / unit": "স্থাপনা / ইউনিট",
    "Sites and hazards": "স্থাপনা ও ঝুঁকি",
    "snapshot": "স্ন্যাপশট",
    "sorted by severity, then distance": "তীব্রতা, তারপর দূরত্ব অনুযায়ী সাজানো",
    "Spot the fire early. Tell the right people. Send every team in knowing what's inside.": "আগুন দ্রুত শনাক্ত করুন। সঠিক মানুষকে জানান। ভেতরে কী আছে জেনে প্রতিটি টিম পাঠান।",
    "spreading": "ছড়াচ্ছে",
    "stable": "স্থির",
    "Station officer": "স্টেশন অফিসার",
    "Street map needs internet. Markers still show the locations.": "রাস্তার ম্যাপের জন্য ইন্টারনেট লাগবে। চিহ্নগুলো তবুও অবস্থান দেখাচ্ছে।",
    "Status": "অবস্থা",
    "Team A": "টিম A",
    "Team B": "টিম B",
    "Team C": "টিম C",
    "Team D": "টিম D",
    "Teams": "টিম",
    "Temperature": "তাপমাত্রা",
    "Time to verify": "যাচাইয়ের সময়",
    "To:": "যেখানে:",
    "Today, 11:20": "আজ, ১১:২০",
    "Total": "মোট",
    "Trend": "প্রবণতা",
    "Use your account to open your dashboard.": "আপনার ড্যাশবোর্ড খুলতে অ্যাকাউন্ট ব্যবহার করুন।",
    "Users and roles": "ব্যবহারকারী ও ভূমিকা",
    "Value & spread": "মূল্য ও বিস্তার",
    "Verifications and users": "যাচাই ও ব্যবহারকারী",
    "Verify each alert within 30 s": "প্রতিটি সতর্কতা ৩০ সেকেন্ডের মধ্যে যাচাই করুন",
    "Waiting for a verdict": "সিদ্ধান্তের অপেক্ষায়",
    "Waiting for operator": "অপারেটরের অপেক্ষায়",
    "Waiting for verification": "যাচাইয়ের অপেক্ষায়",
    "Warehouse": "গুদাম",
    "What happens next:": "এরপর কী হবে:",
    "Yesterday": "গতকাল",
    "Zone": "জোন",
    "Zones": "জোন",
    "Zones and sensor placement": "জোন ও সেন্সর বসানোর পরিকল্পনা",
    "{n} km": "{n} কিমি",
    "{n} members": "{n} জন সদস্য",
    "{n} min ago": "{n} মিনিট আগে",
}

# Texts used by JavaScript (app.js and the dispatch map). Only these are sent to the browser.
JS_STRINGS = [
    "s",
    "auto-escalated",
    "Done (demo).",
    "Confirmed. Siren sent to the guard post and the owner has been alerted (demo).",
    "Marked as monitor. You'll be reminded if the temperature keeps rising (demo).",
    "Marked as a false alarm. The snapshot is saved as a training example (demo).",
    "Severity",
    "High",
    "Medium",
    "Low",
    "Lalbagh Fire Station",
    "Oxidizer",
    "Flammable",
    "Corrosive",
    "Explosive",
]
