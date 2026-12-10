"""Calorie Tracker for Pakistani meals - Streamlit app.

Tabs: Dashboard, Food Log, Foods, Profile.
Data is saved as a JSON file per profile name in the ./data folder.
Groq (free model) is used only for two optional helpers:
  1. estimating nutrition for a custom food,
  2. a short, friendly note about the day.
All calorie targets are calculated by plain formulas, never by the AI.
"""
import json
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from groq import Groq

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
GROQ_MODEL = "llama-3.1-8b-instant"  # free Groq model
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

MEALS = ["Breakfast", "Lunch", "Dinner", "Snacks"]
MEAL_ICONS = {"Breakfast": "🌅", "Lunch": "☀️", "Dinner": "🌙", "Snacks": "🍎"}
NUTRIENTS = ("kcal", "protein", "carbs", "fat")

ACTIVITY = {
    "Sedentary (desk job, little exercise)": 1.2,
    "Lightly active (exercise 1-3 days/week)": 1.375,
    "Moderately active (exercise 3-5 days/week)": 1.55,
    "Very active (hard exercise 6-7 days/week)": 1.725,
}
GOALS = {  # daily calorie adjustment
    "Maintain weight": 0,
    "Gradual loss (about 0.5 kg per week)": -500,
    "Gradual gain (about 0.25 kg per week)": +300,
}
MIN_KCAL = {"Female": 1200, "Male": 1500}  # never go below this
MACRO_SPLIT = {"protein": 0.20, "carbs": 0.50, "fat": 0.30}  # share of calories
KCAL_PER_G = {"protein": 4, "carbs": 4, "fat": 9}

MSG_UNDER_18 = (
    "Calorie targets are not provided for people under 18, because growing "
    "bodies have special needs. Please talk to a doctor or a registered "
    "dietitian. You can still use the food log to see what you eat."
)
MSG_PREGNANT = (
    "Calorie needs change during pregnancy and breastfeeding, so we don't "
    "set a target here. Please talk to your doctor or a registered "
    "dietitian. You can still use the food log to see what you eat."
)

# --------------------------------------------------------------------------
# Food database: name, household portion, grams, kcal, protein, carbs, fat
# (approximate values for typical home cooking, per ONE portion)
# --------------------------------------------------------------------------
FOOD_KEYS = ("name", "portion", "grams", "kcal", "protein", "carbs", "fat")
FOODS = [
    # Breads
    ("Roti (chapati)", "1 medium", 50, 140, 4.5, 28, 1.5),
    ("Tandoori roti", "1 medium", 70, 190, 6, 38, 1.5),
    ("Paratha (plain)", "1 medium", 80, 260, 5, 33, 12),
    ("Aloo paratha", "1 medium", 120, 320, 6, 42, 14),
    ("Naan", "1 piece", 90, 260, 8, 45, 5),
    ("Puri", "1 piece", 35, 130, 2, 15, 7),
    ("Bread (white)", "1 slice", 30, 80, 2.5, 15, 1),
    # Rice dishes
    ("Chawal (plain boiled rice)", "1 cup cooked", 160, 210, 4, 46, 0.5),
    ("Chicken biryani", "1 plate", 300, 480, 22, 60, 16),
    ("Pulao", "1 plate", 250, 400, 14, 52, 14),
    ("Khichdi", "1 bowl", 250, 300, 11, 50, 6),
    # Daal and beans
    ("Daal masoor / moong", "1 bowl (katori)", 200, 190, 11, 27, 5),
    ("Daal chana", "1 bowl (katori)", 200, 230, 12, 30, 7),
    ("Daal mash", "1 bowl (katori)", 200, 220, 12, 28, 7),
    ("Chana masala (chole)", "1 bowl (katori)", 200, 260, 11, 32, 9),
    ("Rajma (red beans)", "1 bowl (katori)", 200, 240, 11, 31, 8),
    # Meat, fish and eggs
    ("Chicken salan (curry)", "1 bowl, 2 pieces", 250, 330, 26, 8, 21),
    ("Chicken karahi", "1 bowl", 250, 380, 28, 7, 26),
    ("Beef / mutton salan", "1 bowl", 250, 420, 26, 8, 31),
    ("Qeema", "1 bowl (katori)", 200, 360, 22, 7, 27),
    ("Seekh kebab", "1 piece", 60, 140, 9, 3, 10),
    ("Chapli kebab", "1 piece", 90, 220, 13, 7, 15),
    ("Chicken tikka", "2 pieces", 100, 170, 24, 3, 7),
    ("Nihari", "1 bowl", 300, 520, 30, 10, 40),
    ("Haleem", "1 bowl", 250, 330, 20, 28, 15),
    ("Boiled egg", "1 egg", 50, 75, 6.5, 0.5, 5),
    ("Omelette (desi)", "1 egg", 60, 125, 7, 1.5, 10),
    ("Fish fry", "1 piece", 120, 220, 20, 6, 13),
    # Vegetables
    ("Aloo gobi", "1 bowl (katori)", 200, 190, 4, 22, 10),
    ("Bhindi (okra)", "1 bowl (katori)", 150, 150, 3, 11, 10),
    ("Saag", "1 bowl (katori)", 200, 210, 9, 10, 15),
    ("Mixed sabzi", "1 bowl (katori)", 200, 170, 4, 18, 9),
    ("Salad (cucumber, tomato, onion)", "1 bowl", 100, 20, 1, 4, 0.2),
    # Dairy and drinks
    ("Dahi (plain yogurt)", "1 katori", 100, 60, 3.5, 4.5, 3.3),
    ("Raita", "1 bowl", 150, 85, 4.5, 7, 4),
    ("Lassi (sweet)", "1 glass", 250, 200, 7, 32, 5),
    ("Doodh (whole milk)", "1 glass", 240, 150, 8, 12, 8),
    ("Chai (milk, 1 tsp sugar)", "1 cup", 150, 65, 2, 9, 2.5),
    ("Chai (milk, no sugar)", "1 cup", 150, 40, 2, 3, 2),
    ("Cold drink (soda)", "1 can", 330, 140, 0, 35, 0),
    # Snacks and sweets
    ("Samosa (aloo)", "1 medium", 70, 200, 3.5, 22, 11),
    ("Pakora", "4 pieces", 80, 200, 5, 18, 12),
    ("Chana chaat", "1 bowl", 150, 195, 9, 28, 5),
    ("Fruit chaat", "1 bowl", 150, 115, 1, 27, 0.5),
    ("Banana", "1 medium", 120, 105, 1.3, 27, 0.4),
    ("Apple", "1 medium", 180, 95, 0.5, 25, 0.3),
    ("Mango", "1 medium", 200, 130, 1.6, 30, 0.8),
    ("Dates (khajoor)", "3 dates", 30, 90, 0.7, 23, 0.1),
    ("Tea biscuit", "2 pieces", 20, 90, 1.2, 14, 3.5),
    ("Suji halwa", "1 small bowl", 100, 240, 3, 33, 11),
    ("Gulab jamun", "1 piece", 50, 150, 2, 22, 6),
    ("Kheer", "1 bowl", 150, 220, 6, 33, 7),
    ("Chips (packet)", "1 small packet", 30, 160, 2, 15, 10),
    ("Ghee / oil", "1 teaspoon", 5, 45, 0, 0, 5),
    ("Sugar", "1 teaspoon", 4, 16, 0, 4, 0),
]
BUILTIN_FOODS = [dict(zip(FOOD_KEYS, row)) for row in FOODS]

# --------------------------------------------------------------------------
# Look and feel (colours work in both light and dark mode)
# --------------------------------------------------------------------------
CSS = """
<style>
.block-container {max-width: 820px; padding-top: 2rem;}
.stButton > button, .stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button {
    width: 100%; min-height: 3.2rem; font-size: 1.1rem; font-weight: 600;
    border-radius: 14px;
}
button[kind="primary"], button[data-testid="stBaseButton-primary"] {
    background-color: #1F7A5C; border-color: #1F7A5C; color: #ffffff;
}
button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover {
    background-color: #17604A; border-color: #17604A; color: #ffffff;
}
div[data-testid="stMetric"] {
    background: rgba(128, 128, 128, 0.12);
    border: 1px solid rgba(128, 128, 128, 0.25);
    border-radius: 16px; padding: 14px 18px;
}
button[data-baseweb="tab"] {font-size: 1.05rem; font-weight: 600;}
</style>
"""


def bar(label, value, goal, unit):
    """A simple progress bar (calm green, never red)."""
    pct = max(0, min(value / goal * 100, 100)) if goal else 0
    st.markdown(
        f'<div style="margin:6px 0 14px">'
        f'<div style="display:flex;justify-content:space-between;font-weight:600">'
        f"<span>{label}</span><span>{value:.0f} / {goal:.0f} {unit}</span></div>"
        f'<div style="height:14px;border-radius:8px;background:rgba(128,128,128,.25);overflow:hidden">'
        f'<div style="width:{pct:.0f}%;height:100%;background:#1F7A5C"></div></div></div>',
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------
# Saving and loading (one JSON file per profile name)
# --------------------------------------------------------------------------
def empty_data():
    return {"profile": {}, "custom_foods": [], "log": []}


def load_data(user):
    path = DATA_DIR / f"{user}.json"
    if path.exists():
        try:
            return {**empty_data(), **json.loads(path.read_text())}
        except json.JSONDecodeError:
            pass
    return empty_data()


def save_data():
    path = DATA_DIR / f"{st.session_state.user}.json"
    path.write_text(json.dumps(st.session_state.data, indent=2))


def db():
    return st.session_state.data


def today():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Asia/Karachi")).date()
    except Exception:
        return date.today()


# --------------------------------------------------------------------------
# Calculations
# --------------------------------------------------------------------------
def calculate_target(p):
    """Mifflin-St Jeor + activity factor + goal. Returns every step."""
    if not p:
        return None
    if p["age"] < 18:
        return {"blocked": MSG_UNDER_18}
    if p["sex"] == "Female" and p.get("pregnant_or_bf"):
        return {"blocked": MSG_PREGNANT}

    const = 5 if p["sex"] == "Male" else -161
    bmr = 10 * p["weight_kg"] + 6.25 * p["height_cm"] - 5 * p["age"] + const
    factor = ACTIVITY[p["activity"]]
    maintenance = bmr * factor
    adjust = GOALS[p["goal"]]
    raw = maintenance + adjust
    floor = MIN_KCAL[p["sex"]]
    target = max(raw, floor)
    return {
        "p": p, "const": const, "bmr": bmr, "factor": factor,
        "maintenance": maintenance, "adjust": adjust, "raw": raw,
        "floor": floor, "target": target, "raised": raw < floor,
        "macros": {m: target * share / KCAL_PER_G[m] for m, share in MACRO_SPLIT.items()},
    }


def show_calculation(t):
    p = t["p"]
    sign = "+ 5" if t["const"] == 5 else "− 161"
    st.markdown(
        f"""
**Step 1 - Basic needs (BMR), Mifflin-St Jeor**  
`(10 × {p['weight_kg']:g} kg) + (6.25 × {p['height_cm']:.0f} cm) − (5 × {p['age']}) {sign} = {t['bmr']:.0f} kcal`

**Step 2 - Add daily activity**  
`{t['bmr']:.0f} × {t['factor']} = {t['maintenance']:.0f} kcal` (maintenance)

**Step 3 - Apply your goal**  
`{t['maintenance']:.0f} {t['adjust']:+d} = {t['raw']:.0f} kcal`

**Step 4 - Safety check**  
The lowest target we allow is {t['floor']} kcal for {p['sex'].lower()}s.
{"Your result was below this, so we raised it to the minimum. For a bigger change, please see a dietitian." if t['raised'] else "Your result is above this minimum."}

**Your daily target: {t['target']:.0f} kcal**

Macro goals use a general split of 20% protein, 50% carbs and 30% fat:
protein {t['macros']['protein']:.0f} g, carbs {t['macros']['carbs']:.0f} g, fat {t['macros']['fat']:.0f} g.
"""
    )


def entries_on(day):
    return [e for e in db()["log"] if e["date"] == day.isoformat()]


def totals(entries):
    return {k: sum(e["qty"] * e[k] for e in entries) for k in NUTRIENTS}


def all_foods():
    return BUILTIN_FOODS + db()["custom_foods"]


def food_label(f):
    return f"{f['name']} - {f['portion']} ({f['grams']:g} g)"


# --------------------------------------------------------------------------
# Groq helpers (optional features)
# --------------------------------------------------------------------------
def ask_groq(system, prompt, json_mode=False):
    try:
        key = st.secrets["GROQ_API_KEY"]
    except Exception:
        raise RuntimeError("GROQ_API_KEY is not set")
    extra = {"response_format": {"type": "json_object"}} if json_mode else {}
    reply = Groq(api_key=key).chat.completions.create(
        model=GROQ_MODEL,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=400,
        **extra,
    )
    return reply.choices[0].message.content


AI_FOOD_SYSTEM = (
    "You estimate nutrition for Pakistani home-cooked food. Reply with JSON only, "
    "with these keys: name (string), portion (a household portion such as "
    "'1 katori' or '1 roti'), grams (number), kcal, protein, carbs, fat "
    "(numbers, for ONE portion, typical home cooking)."
)
AI_NOTE_SYSTEM = (
    "You are a kind nutrition coach for people eating Pakistani home food. "
    "In under 70 words give one encouraging observation and one practical idea "
    "(for example adding dahi, salad or daal). Never shame or judge, and never use "
    "words like bad, cheat, guilty or failed. Do not change the calorie target "
    "and do not give medical advice. If intake is above the target, be reassuring."
)


# --------------------------------------------------------------------------
# Custom food form callbacks
# --------------------------------------------------------------------------
CF_DEFAULTS = {"cf_name": "", "cf_portion": "", "cf_grams": 100.0, "cf_kcal": 0.0,
               "cf_protein": 0.0, "cf_carbs": 0.0, "cf_fat": 0.0}


def ai_fill_food():
    s = st.session_state
    if not s.cf_desc.strip():
        s.cf_msg = ("warning", "Describe the food first, for example: 1 plate aloo keema.")
        return
    try:
        d = json.loads(ask_groq(AI_FOOD_SYSTEM, s.cf_desc, json_mode=True))
        s.cf_name = str(d["name"])[:60]
        s.cf_portion = str(d["portion"])[:40]
        s.cf_grams = min(max(float(d["grams"]), 1.0), 3000.0)
        for key in ("kcal", "protein", "carbs", "fat"):
            s["cf_" + key] = min(max(float(d[key]), 0.0), 5000.0)
        s.cf_msg = ("success", "Estimate filled in. Please check the numbers, then save.")
    except Exception:
        s.cf_msg = ("error", "Could not get an estimate right now. You can type the numbers yourself.")


def save_custom_food():
    s = st.session_state
    if not s.cf_name.strip() or not s.cf_portion.strip() or s.cf_kcal <= 0:
        s.cf_msg = ("warning", "Please enter a name, a portion and calories above 0.")
        return
    db()["custom_foods"].append({
        "name": s.cf_name.strip(), "portion": s.cf_portion.strip(),
        "grams": s.cf_grams, "kcal": s.cf_kcal, "protein": s.cf_protein,
        "carbs": s.cf_carbs, "fat": s.cf_fat, "custom": True,
    })
    save_data()
    s.cf_msg = ("success", f"Saved {s.cf_name.strip()}. You can now find it in the food log.")
    for key, value in CF_DEFAULTS.items():
        s[key] = value
    s.cf_desc = ""


def show_message(key):
    if key in st.session_state:
        kind, text = st.session_state.pop(key)
        getattr(st, kind)(text)


# --------------------------------------------------------------------------
# Tabs
# --------------------------------------------------------------------------
def profile_tab():
    p = db()["profile"]
    st.subheader("Your profile")
    c1, c2 = st.columns(2)
    age = c1.number_input("Age (years)", 5, 100, int(p.get("age", 30)))
    sexes = ["Female", "Male"]
    sex = c2.selectbox("Sex", sexes, index=sexes.index(p.get("sex", "Female")))
    pregnant = st.checkbox("I am pregnant or breastfeeding", value=p.get("pregnant_or_bf", False))

    unit = st.radio("Height unit", ["cm", "ft & in"], horizontal=True,
                    index=0 if p.get("unit", "cm") == "cm" else 1)
    saved_cm = float(p.get("height_cm", 165.0))
    if unit == "cm":
        height_cm = st.number_input("Height (cm)", 100.0, 230.0, saved_cm, 1.0)
    else:
        total_in = saved_cm / 2.54
        a, b = st.columns(2)
        feet = a.number_input("Feet", 3, 7, int(total_in // 12))
        inches = b.number_input("Inches", 0.0, 11.5, float(round(total_in % 12)), 0.5)
        height_cm = (feet * 12 + inches) * 2.54

    weight = st.number_input("Weight (kg)", 25.0, 250.0, float(p.get("weight_kg", 65.0)), 0.5)
    activities, goals = list(ACTIVITY), list(GOALS)
    activity = st.selectbox("Activity level", activities,
                            index=activities.index(p.get("activity", activities[0])))
    goal = st.radio("Goal", goals, index=goals.index(p.get("goal", goals[0])))

    if st.button("Save profile", type="primary"):
        db()["profile"] = {
            "age": int(age), "sex": sex, "pregnant_or_bf": pregnant, "unit": unit,
            "height_cm": round(height_cm, 1), "weight_kg": weight,
            "activity": activity, "goal": goal,
        }
        save_data()
        st.success("Profile saved.")

    t = calculate_target(db()["profile"])
    if t and "blocked" in t:
        st.info(t["blocked"])
    elif t:
        st.divider()
        st.subheader("How your target is calculated")
        show_calculation(t)

    st.divider()
    st.subheader("Backup")
    st.caption("Download a copy of your data, and restore it later if needed.")
    st.download_button("Download my data", json.dumps(db(), indent=2),
                       file_name=f"calorie-tracker-{st.session_state.user}.json",
                       mime="application/json")
    upload = st.file_uploader("Restore from a backup file", type="json")
    if upload and st.button("Restore this backup"):
        try:
            new = json.load(upload)
            if not all(k in new for k in ("profile", "custom_foods", "log")):
                raise ValueError
            st.session_state.data = new
            save_data()
            st.rerun()
        except Exception:
            st.error("That file doesn't look like a Calorie Tracker backup.")


def foods_tab():
    st.subheader("Food database")
    query = st.text_input("Search foods", placeholder="e.g. daal, roti, biryani")
    rows = [f for f in all_foods() if query.lower() in f["name"].lower()]
    if rows:
        df = pd.DataFrame(rows)[list(FOOD_KEYS)]
        df.columns = ["Food", "Portion", "Grams", "Calories", "Protein (g)", "Carbs (g)", "Fat (g)"]
        st.dataframe(df, hide_index=True)
    else:
        st.info("No foods match. You can add it below as a custom food.")
    st.caption("Values are estimates for typical home cooking. Your recipe may differ.")

    st.divider()
    st.subheader("Add your own food")
    for key, value in CF_DEFAULTS.items():
        st.session_state.setdefault(key, value)
    st.text_input("Describe it and let AI estimate (optional)", key="cf_desc",
                  placeholder="e.g. 1 plate aloo keema with 1 roti")
    st.button("✨ Estimate with AI", on_click=ai_fill_food)
    show_message("cf_msg")

    st.text_input("Food name", key="cf_name")
    st.text_input("Portion (e.g. 1 katori)", key="cf_portion")
    st.number_input("Grams per portion", 1.0, 3000.0, key="cf_grams", step=10.0)
    st.number_input("Calories per portion", 0.0, 5000.0, key="cf_kcal", step=10.0)
    c1, c2, c3 = st.columns(3)
    c1.number_input("Protein (g)", 0.0, 500.0, key="cf_protein", step=1.0)
    c2.number_input("Carbs (g)", 0.0, 800.0, key="cf_carbs", step=1.0)
    c3.number_input("Fat (g)", 0.0, 500.0, key="cf_fat", step=1.0)
    st.button("Save food", type="primary", on_click=save_custom_food)

    customs = db()["custom_foods"]
    if customs:
        with st.expander("Remove one of my foods"):
            names = [food_label(f) for f in customs]
            choice = st.selectbox("Food", names)
            if st.button("Remove food"):
                del customs[names.index(choice)]
                save_data()
                st.rerun()
            st.caption("Entries already in your log are kept.")


def log_tab():
    st.subheader("Food log")
    options = {food_label(f): f for f in all_foods()}
    c1, c2 = st.columns(2)
    day = c1.date_input("Date", today(), max_value=today())
    meal = c2.selectbox("Meal", MEALS)
    choice = st.selectbox("Food (type to search)", list(options))
    qty = st.number_input("How many portions?", 0.25, 20.0, 1.0, 0.25)
    f = options[choice]
    st.caption(f"{qty * f['kcal']:.0f} kcal  |  protein {qty * f['protein']:.0f} g  |  "
               f"carbs {qty * f['carbs']:.0f} g  |  fat {qty * f['fat']:.0f} g")

    if st.button("Add to log", type="primary"):
        db()["log"].append({
            "id": uuid.uuid4().hex[:8], "date": day.isoformat(), "meal": meal,
            "food": f["name"], "portion": f["portion"], "qty": qty,
            **{k: f[k] for k in NUTRIENTS},
        })
        save_data()
        st.toast(f"Added {f['name']} to {meal.lower()}")

    st.divider()
    entries = entries_on(day)
    st.markdown(f"**{day.strftime('%A %d %B')}: {totals(entries)['kcal']:.0f} kcal**")
    if not entries:
        st.info("Nothing logged for this day yet. Add your first meal above.")
    for m in MEALS:
        items = [e for e in entries if e["meal"] == m]
        if items:
            st.markdown(f"##### {MEAL_ICONS[m]} {m}: {totals(items)['kcal']:.0f} kcal")
            for e in items:
                st.write(f"{e['food']} x {e['qty']:g} ({e['portion']}) - {e['qty'] * e['kcal']:.0f} kcal")

    if entries:
        with st.expander("Edit or delete an entry"):
            labels = {e["id"]: f"{e['meal']}: {e['food']} x {e['qty']:g}" for e in entries}
            eid = st.selectbox("Choose entry", list(labels), format_func=labels.get)
            e = next(x for x in entries if x["id"] == eid)
            new_qty = st.number_input("Portions", 0.25, 20.0, float(e["qty"]), 0.25, key=f"q{eid}")
            new_meal = st.selectbox("Meal", MEALS, index=MEALS.index(e["meal"]), key=f"m{eid}")
            b1, b2 = st.columns(2)
            if b1.button("Save changes", type="primary", key=f"s{eid}"):
                e["qty"], e["meal"] = new_qty, new_meal
                save_data()
                st.rerun()
            if b2.button("Delete entry", key=f"d{eid}"):
                db()["log"].remove(e)
                save_data()
                st.rerun()


def dashboard_tab():
    day = today()
    entries = entries_on(day)
    eaten = totals(entries)
    t = calculate_target(db()["profile"])
    st.subheader(f"Today, {day.strftime('%A %d %B')}")

    if t is None:
        st.info("Set up your profile in the Profile tab to see your daily target.")
    elif "blocked" in t:
        st.info(t["blocked"])

    if t and "target" in t:
        remaining = t["target"] - eaten["kcal"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Target", f"{t['target']:.0f} kcal")
        c2.metric("Eaten", f"{eaten['kcal']:.0f} kcal")
        c3.metric("Remaining" if remaining >= 0 else "Above target by", f"{abs(remaining):.0f} kcal")
        bar("Calories", eaten["kcal"], t["target"], "kcal")
        if remaining < 0:
            st.caption("You're a little past today's target. That's okay - one day doesn't "
                       "define your progress, and tomorrow is a fresh start.")
        for m, label in (("protein", "Protein"), ("carbs", "Carbs"), ("fat", "Fat")):
            bar(label, eaten[m], t["macros"][m], "g")
        with st.expander("How is my target calculated?"):
            show_calculation(t)
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Eaten", f"{eaten['kcal']:.0f} kcal")
        c2.metric("Protein", f"{eaten['protein']:.0f} g")
        c3.metric("Carbs", f"{eaten['carbs']:.0f} g")
        c4.metric("Fat", f"{eaten['fat']:.0f} g")

    # 7-day trend
    st.subheader("Last 7 days")
    days = [day - timedelta(days=i) for i in range(6, -1, -1)]
    daily = [totals(entries_on(d))["kcal"] for d in days]
    trend = pd.DataFrame({"Calories eaten": daily}, index=pd.to_datetime(days))
    st.bar_chart(trend)
    logged = [k for k in daily if k > 0]
    if logged:
        st.caption(f"You logged {len(logged)} of 7 days. Average on those days: "
                   f"{sum(logged) / len(logged):.0f} kcal.")
    else:
        st.caption("Log a meal to start your trend. Every entry counts.")

    # Optional AI note
    if t and "target" in t:
        if st.button("✨ Get a friendly note about today"):
            summary = (f"Target {t['target']:.0f} kcal. Eaten so far: {eaten['kcal']:.0f} kcal, "
                       f"protein {eaten['protein']:.0f} g, carbs {eaten['carbs']:.0f} g, "
                       f"fat {eaten['fat']:.0f} g. Foods: "
                       f"{', '.join(e['food'] for e in entries) or 'none yet'}.")
            with st.spinner("Thinking..."):
                try:
                    st.info(ask_groq(AI_NOTE_SYSTEM, summary))
                except Exception:
                    st.warning("The AI note isn't available right now. Please try again later.")


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------
st.set_page_config(page_title="Calorie Tracker", page_icon="🥘")
st.markdown(CSS, unsafe_allow_html=True)

st.sidebar.header("Profile name")
name = st.sidebar.text_input("Your name", "guest", label_visibility="collapsed",
                             help="Your data is saved under this name.")
user = re.sub(r"[^a-z0-9_-]", "", name.lower())[:30] or "guest"
if st.session_state.get("user") != user:
    st.session_state.user = user
    st.session_state.data = load_data(user)
st.sidebar.caption("Light or dark mode: open the menu (top right) → Settings → Theme.")
st.sidebar.caption("General information only. Not medical advice.")

st.title("🥘 Calorie Tracker")
tab_dash, tab_log, tab_foods, tab_profile = st.tabs(["Dashboard", "Food Log", "Foods", "Profile"])

# Fill the tabs in this order so the dashboard always shows the latest changes.
with tab_profile:
    profile_tab()
with tab_foods:
    foods_tab()
with tab_log:
    log_tab()
with tab_dash:
    dashboard_tab()
