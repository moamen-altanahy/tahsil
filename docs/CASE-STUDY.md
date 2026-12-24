# Tahsil - case study / دراسة حالة

## English

**The problem.** A wholesaler's collector starts the day with a printed statement and a phone. The
statement is a week old, the phone has no app, and by the evening the office has a pile of receipts
and a spreadsheet that someone has to retype. Money collected in a street with no signal is money the
office cannot see until the rep is back.

**What I built.** A phone app for the collector and a summary for the manager, on one Postgres
database. The route is ordered by how late the money is and how much of it there is, the payment is
recorded at the counter with a photo and a location, and the receipt is shareable before the rep
leaves the shop. If the network is down the payment waits on the phone and goes up on its own later.

**The three parts worth looking at.**

1. **A retry cannot collect twice.** Every payment carries a `client_uuid` the phone generates once;
   the database has a unique index on it, and a repeat POST is answered with the existing row. The
   phone can be closed, the queue can be re-sent, the connection can drop mid-request, and the
   customer is charged once.
2. **The route is a rule, not a habit.** The aging bucket decides the order, the amount orders inside
   the bucket, and a test pins it. A collector cannot quietly skip the 90-day list.
3. **The money moves in one transaction.** The payment row and the invoice's new paid balance are
   written together, so the balance can never disagree with the receipts.

**What it does not do.** It is not a store app: it is an installable web app (PWA). It does not send
SMS to customers, it does not integrate with an accounting package, and it does not work as a
multi-tenant product - one wholesaler's book per deployment.

**Numbers.** The test count, coverage, the measured p95 and the restore drill result on the live
status page (`/status`) come from the last CI run, not from this document.

## العربية

**المشكلة.** مندوب التحصيل يبدأ يومه بكشف مطبوع وتليفون. الكشف قديم بأسبوع، والتليفون لا يحمل
تطبيقاً، وفي آخر اليوم تصل المكتب فواتير وإيصالات وملف إكسل يحتاج من يعيد كتابته. والمال الذي يُحصَّل
في شارع بلا شبكة لا يراه المكتب إلا بعد عودة المندوب.

**ما بُني.** تطبيق على تليفون المندوب وشاشة ملخص للمدير، على قاعدة Postgres واحدة. خط السير مرتب
بقدم الدين ثم بالمبلغ، والدفعة تُسجَّل عند العميل بصورة وموقع، والإيصال جاهز للمشاركة قبل أن يغادر
المندوب المحل. ولو انقطعت الشبكة تنتظر الدفعة على التليفون وتُرسل وحدها لاحقاً.

**ثلاثة أشياء تستحق النظر.**

1. **إعادة الإرسال لا تحسب المبلغ مرتين.** كل دفعة تحمل معرّفاً يولّده التليفون مرة واحدة، والقاعدة
   عليها فهرس فريد، وإعادة الإرسال تُجاب بالصف الموجود. يمكن إغلاق التطبيق، وإعادة إرسال القائمة،
   وانقطاع الاتصال في منتصف الطلب، والعميل يُحسب مرة واحدة.
2. **الترتيب قاعدة لا عادة.** شريحة التأخير تحدد الترتيب والمبلغ يرتب داخل الشريحة، واختبار يثبّت ذلك.
   لا يستطيع المندوب أن يتجاهل قائمة الـ90 يوماً بهدوء.
3. **المال يتحرك في معاملة واحدة.** صف الدفعة ورصيد الفاتورة الجديد يُكتبان معاً، فلا يمكن أن يختلف
   الرصيد عن الإيصالات.

**ما لا يفعله.** ليس تطبيق متجر: هو تطبيق ويب قابل للتثبيت (PWA). لا يرسل رسائل للعملاء، ولا يتكامل مع
برنامج محاسبة، ولا يعمل كمنتج متعدد الشركات — دفتر تاجر واحد لكل نسخة.

**الأرقام.** عدد الاختبارات والتغطية وزمن الاستجابة المقاس ونتيجة اختبار الاستعادة على صفحة الحالة
(`/status`) كلها من آخر تشغيل CI، لا من هذا الملف.
