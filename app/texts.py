# app/texts.py

from html import escape


def main_welcome(user):
    name = escape(user.get("full_name") or "مستخدم")
    balance = int(user.get("balance") or 0)
    locked = int(user.get("locked_balance") or 0)
    invested = int(user.get("total_invested") or 0)
    profit = int(user.get("total_profit") or 0)

    return f"""
<b>أهلًا بك في التضامن</b>

منصة متقدمة لإدارة النقاط، الاستثمار الذكي، والتمويل المباشر  
بتجربة احترافية وآمنة بالكامل

━━━━━━━━━━━━━━━
<b>📊 معلوماتك</b>

👤 الاسم: {name}
💰 الرصيد: {balance:,} نقطة
🔒 المحجوز: {locked:,} نقطة
📈 إجمالي الاستثمار: {invested:,}
💸 إجمالي الأرباح: {profit:,}

━━━━━━━━━━━━━━━
اختر من القائمة أدناه لإدارة حسابك
"""


MAIN_MENU_TEXT = """
<b>القائمة الرئيسية</b>

اختر القسم المطلوب
"""


PROFILE_TEXT = """
<b>الملف الشخصي</b>

هنا تقدر تتابع بياناتك الكاملة وإدارة حسابك
"""


INVEST_TEXT = """
<b>الاستثمار</b>

اختر الخطة المناسبة وابدأ بتحقيق أرباح يومية
"""


LOANS_TEXT = """
<b>القروض</b>

احصل على تمويل مباشر مع نظام سداد مرن وآمن
"""


PAYMENTS_TEXT = """
<b>شراء النقاط</b>

اختر وسيلة الدفع وأضف رصيدك بسهولة
"""


MARKET_TEXT = """
<b>سوق النقاط</b>

بيع وشراء النقاط داخل السوق بشكل آمن ومنظم
"""


WITHDRAW_TEXT = """
<b>السحب</b>

اسحب أرباحك بكل سهولة وأمان
"""


TRANSFER_TEXT = """
<b>التحويل</b>

حول النقاط بين المستخدمين بسرعة وأمان
"""


SUPPORT_TEXT = """
<b>الدعم الفني</b>

تواصل معنا لأي استفسار أو مشكلة
"""