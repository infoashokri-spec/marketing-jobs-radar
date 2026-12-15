# Marketing Jobs Radar

فحص فرص التسويق والإعلانات والسيو والتصميم عن بُعد وفي المنطقة العربية. يعرض موجزًا عربيًا بروابط الإعلانات الأصلية من آخر 14 يومًا. أولوية الفرز للتخصصات الإعلانية والسيو ثم الأحدث.

## عرض النتائج

تتحدث [نتائج الفحص](https://raw.githubusercontent.com/infoashokri-spec/marketing-jobs-radar/feed/jobs.json) في فرع `feed`. يتضمن الملف وقت إنشاء النسخة، وآخر محاولة ونجاح لكل مصدر، والروابط الفريدة في `jobs`. يحتفظ الموجز بالإعلانات السابقة ضمن نافذة 14 يومًا عند تعذّر التحديث. تواريخ الفحص والنشر بالتوقيت العالمي UTC.

يُطلب تشغيل الفحص كل 15 دقيقة، وقد يتأخر حسب توفر خوادم GitHub. تُراجع المصادر المستحقة فقط. فترة الانتظار الدنيا لبعيد ومستقل 15 دقيقة، ومرجان 30 دقيقة، وWe Work Remotely ساعة، وScale Army ساعتان، وRemotive ست ساعات، وHimalayas يوم. للتشغيل اليدوي اختر **Actions → Marketing jobs → Run workflow**. يعرض الملخص آخر حالة لكل مصدر.

## المصادر

- [بعيد](https://baaeed.com/feeds/jobs) و[مستقل](https://mostaql.com/rss)
- [We Work Remotely](https://weworkremotely.com/) لقسمي التسويق والتصميم
- [Himalayas](https://github.com/Himalayas-App/remote-jobs-rss-feed) و[Remotive](https://remotive.com/) و[Scale Army](https://jobs.ashbyhq.com/Scale%20Army%20Careers)
- [مرجان](https://www.mourjan.com/sa/jeddah/sales-and-marketing/vacancies/) للصفحة الأولى من قسم المبيعات والتسويق في جدة

تقتصر النتائج على ما يتيحه كل مصدر وقت الفحص. قد تتأخر البيانات، وقد يمنع المصدر القراءة من خوادم GitHub. راجع شروط البلد واللغة وتاريخ الإغلاق في الإعلان. يُزال تكرار الرابط داخل الفحص الواحد، وقد تتكرر الفرصة في الفحوص اللاحقة.

## تشغيل محلي

يحتاج Python 3.11 أو أحدث. لا يحتاج مفاتيح أو حزمًا خارجية.

```sh
python3 -m unittest -v
python3 scan.py
```

ينتج ملفي `report.md` و`jobs.json` محليًا. لا يرسل رسائل ولا يتقدم للوظائف. المخرجات في التشغيل العام مرئية للآخرين، لذا لا تُدخل بيانات شخصية أو روابط خاصة.

أفكار مشابهة في [Job Radar](https://github.com/nbgabriel/job-radar) و[FreshRSS](https://github.com/FreshRSS/FreshRSS).
