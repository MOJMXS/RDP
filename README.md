# RDP

مستودع يضم مشروعين مستقلين:

## 1. RDP عبر GitHub Actions

`.github/workflows/main.yml` — وركفلو يدوي (`workflow_dispatch`) يجهّز جهاز
`windows-latest` للوصول عبر سطح المكتب البعيد.

## 2. ClipVault — حافظة دائمة لكل ما تنسخه

[`clipvault/`](clipvault/) — تطبيق سطح مكتب لويندوز يعمل في الخلفية، يلتقط كل نص
وكل صورة تنسخها ويحفظها في قاعدة بيانات محلية دائمة، مع بحث فوري بالعربية
والإنجليزية وإعادة نسخ بضغطة واحدة.

```bat
cd clipvault
pip install -r requirements.txt
pythonw run.pyw
```

التفاصيل الكاملة في [`clipvault/README.md`](clipvault/README.md).
