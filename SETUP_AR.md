# تشغيل Orange Hub خطوة خطوة

4 مراحل، حوالي 15 دقيقة. مش محتاج تنزّل أي برنامج على الكمبيوتر، كله من المتصفح.

---

## المرحلة 1: ريبو لحفظ التقارير

1. افتح [github.com/new](https://github.com/new).
2. في **Repository name** اكتب: `orange-hub-data`
3. اختار **Private**.
4. علّم على **Add a README file** (عشان الريبو ميبقاش فاضي).
5. اضغط **Create repository**.

---

## المرحلة 2: التوكن (مفتاح البوابة للـ GitHub)

1. افتح [github.com/settings/personal-access-tokens/new](https://github.com/settings/personal-access-tokens/new).
   (أو: صورتك فوق ← Settings ← Developer settings في آخر القايمة الشمال ← Personal access tokens ← Fine-grained tokens ← Generate new token)
2. **Token name**: اكتب `orange-hub`
3. **Expiration**: اختار مدة طويلة، مثلاً 1 year (وحط تذكير تجدده قبلها).
4. **Repository access**: اختار **Only select repositories**، وبعدين من القايمة اختار `orange-hub-data`.
5. تحت **Permissions** ← **Repository permissions** ← **Contents**: اختار **Read and write**.
6. اضغط **Generate token** تحت خالص.
7. **انسخ التوكن دلوقتي** (بيبدأ بـ `github_pat_`) وحطه في Notepad مؤقتًا. GitHub مش هيوريهولك تاني.

---

## المرحلة 3: نشر البوابة على Streamlit

1. افتح [share.streamlit.io](https://share.streamlit.io) وادخل بحسابك.
2. اضغط **Create app** فوق على اليمين.
3. اختار **Deploy a public app from GitHub** (أو "Yup, I have an app").
4. **Repository**: اختار `husseinali77121-cell/orange-hub`
5. **Branch**: `main`
6. **Main file path**: `app.py`
7. **App URL** (اختياري): اكتب اسم سهل، مثلاً `orange-hub`
8. اضغط **Advanced settings**.
9. في خانة **Secrets** الصق النص ده:

```toml
github_token = "حط التوكن هنا"
data_repo = "husseinali77121-cell/orange-hub-data"

[users.hussein]
name = "د. حسين علي"
role = "admin"
password = "اكتب كلمة سر هنا"
```

10. غيّر حاجتين بس:
    - `حط التوكن هنا` ← الصق التوكن اللي نسخته (سيب علامات التنصيص " " زي ما هي).
    - `اكتب كلمة سر هنا` ← كلمة السر اللي هتدخل بيها.
11. اضغط **Save** وبعدين **Deploy**.
12. استنى دقيقتين لحد ما البوابة تفتح.

> لو Streamlit قالك إن عندك private app بالفعل: البوابة تقدر تبقى Public عادي، لأن محدش يقدر يدخل من غير اسم المستخدم وكلمة السر. افتح البوابة ← **Share** فوق على اليمين ← **Make this app public**.

---

## المرحلة 4: أول دخول

1. افتح لينك البوابة.
2. **اسم المستخدم**: `hussein`
3. **كلمة السر**: اللي كتبتها في الخطوة 10.
4. من القايمة الشمال افتح **حالة الربط**. لازم تلاقي «حفظ التقارير · متوصل» باللون الأخضر.

خلاص، البوابة شغالة. صفحة «مراجعة التقارير» وقائمة الأسعار شغالين من دلوقتي.

---

## بعدين: إضافة موظف

1. share.streamlit.io ← جنب البوابة اضغط **⋮** ← **Settings** ← **Secrets**.
2. انزل لآخر النص والصق:

```toml
[users.reception_lacite]
name = "استقبال لاسيتيه"
role = "staff"
branch = "La Cite"
password = "كلمة سر الموظف"
```

3. غيّر:
   - `reception_lacite` ← اسم الدخول بتاعه (إنجليزي من غير مسافات).
   - `role`: `staff` موظف يسجل ويسلّم · `reviewer` يراجع ويعتمد التقارير · `admin` كل حاجة · `doctor` دكتور محوِّل.
   - `branch`: `"La Cite"` أو `"Diamond"`، أو `""` لو يشوف الفرعين.
4. **Save**. البوابة بتتحدث لوحدها في دقيقة.

## بعدين: أرقام البرامج التانية على لوحة النهارده

كل برنامج بيحتاج سطرين في الـ Secrets، والتوكن لازم يقدر يقرا ريبو الداتا بتاعه
(GitHub ← نفس التوكن ← Edit ← ضيف الريبو في Repository access). الأمثلة في آخر ملف
`.streamlit/secrets.toml.example`. لو مش متأكد ريبو الداتا بتاع برنامج اسمه إيه، بص على
`github_repo` في Secrets البرنامج ده.
