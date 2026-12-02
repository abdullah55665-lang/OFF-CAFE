# دليل تنزيل سلمى على الـ VPS

هذا الدليل يركّب سلمى على سيرفرك بشكل معزول تماماً عن أي برنامج شغال عندك: مجلد خاص، حاويات Docker خاصة، شبكة خاصة، وقاعدة بيانات خاصة لا تُفتح للإنترنت.

## 1. المتطلبات

- سيرفر Linux (Ubuntu 22.04 أو أحدث) مع صلاحية SSH.
- Docker و Docker Compose:
  ```bash
  docker --version && docker compose version
  ```
  إذا غير موجودين: `curl -fsSL https://get.docker.com | sh`
- دومين أو ساب-دومين، مثلاً `salma.offcafe.ae`، تضيف له سجل **A** في إعدادات الدومين يشير إلى IP السيرفر.

## 2. افحص السيرفر قبل أي شيء (لا تغيّر شيئاً)

```bash
sudo ss -ltnp | grep -E ':80 |:443 ' || echo "المنفذان 80 و443 فاضيين"
docker ps
```

- إذا **المنفذان 80 و443 فاضيين**، استخدم الطريقة (أ): Caddy المرفق يصدر شهادة HTTPS تلقائياً.
- إذا **عندك Nginx أو Caddy شغال** لبرامج أخرى، استخدم الطريقة (ب): سلمى تشتغل على منفذ داخلي، وتضيف لها موقعاً في الـ Nginx الموجود.

## 3. تنزيل الكود

المستودع خاص، فتحتاج توكن GitHub للقراءة أو Deploy key.

```bash
sudo mkdir -p /opt/salma && sudo chown $USER /opt/salma
git clone https://github.com/abdullah55665-lang/OFF-CAFE.git /opt/salma
cd /opt/salma/deploy
cp .env.example .env
```

## 4. الإعدادات (`deploy/.env`)

ولّد كلمات سر قوية:

```bash
openssl rand -base64 32   # للـ DB_PASSWORD
openssl rand -base64 32   # للـ BACKUP_PASSPHRASE
openssl rand -hex 16      # للـ SALMA_LOYVERSE_WEBHOOK_SECRET
```

افتح `.env` وعبّئ:

| المتغير | القيمة |
|---|---|
| `DOMAIN` | الدومين مثل `salma.offcafe.ae` |
| `DB_PASSWORD` | كلمة سر قاعدة البيانات |
| `BACKUP_PASSPHRASE` | كلمة سر تشفير النسخ الاحتياطية. **احفظها عندك خارج السيرفر، بدونها لا يمكن استرجاع أي نسخة.** |
| `BACKUP_HOUR` | ساعة النسخ بتوقيت UTC. القيمة `22` تعني 2 الفجر بتوقيت دبي، بعد التقفيل |
| `SALMA_TELEGRAM_BOT_TOKEN` | رمز بوت تيليجرام (الخطوة 8) |
| `SALMA_LOYVERSE_TOKEN` | مفتاح Loyverse (الخطوة 9) |

## 5. التشغيل

**(أ) بدون خادم ويب آخر:**

```bash
docker compose --profile caddy up -d --build
```

**(ب) مع Nginx موجود:**

```bash
docker compose up -d --build     # سلمى على 127.0.0.1:8090 فقط
```

ثم أضف موقعاً في Nginx، مثلاً `/etc/nginx/sites-available/salma`:

```nginx
server {
    server_name salma.offcafe.ae;
    client_max_body_size 15m;
    location / {
        proxy_pass http://127.0.0.1:8090;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;          # مهم للتحديث اللحظي
        proxy_read_timeout 1h;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/salma /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d salma.offcafe.ae
```

افحص أن كل شيء يعمل:

```bash
docker compose ps
curl -s https://salma.offcafe.ae/api/health    # يجب أن يرجع {"ok":true,...}
```

## 6. إنشاء حسابك الأساسي (المالك الرئيسي)

```bash
docker compose exec app python -m app.cli bootstrap \
  --name "عبدالله" --username abdullah --password 'كلمة-سر-قوية-10-أحرف-على-الأقل' --pin 4321
```

هذا ينشئ حسابك والمطاعم الثلاثة: أوف كافيه، ركن المزاج، ليت نايت.

> لا تشغّل `seed-demo` على السيرفر الحقيقي. هذا الأمر يضيف بيانات تجريبية، والنظام يرفض تشغيله في وضع production.

## 7. أول دخول من الآيفون

1. افتح الرابط في **Safari**.
2. اختر «جهازي الشخصي»، اكتب اسمه، واضغط تسجيل.
3. ادخل باسم المستخدم وكلمة السر. الجهاز يُعتمد تلقائياً لأنك المالك الرئيسي.
4. من **الإعدادات ← حسابي والأمان** فعّل **التحقق بخطوتين** (Google Authenticator).
5. من زر المشاركة في Safari اختر **إضافة إلى الشاشة الرئيسية**، فيصير التطبيق مثل أي برنامج على الهاتف.

## 8. تنبيهات تيليجرام (تصلك والجوال مقفل)

1. في تيليجرام افتح **@BotFather**، أرسل `/newbot`، وانسخ الرمز (Token).
2. ضع الرمز في `SALMA_TELEGRAM_BOT_TOKEN` داخل `.env`، ثم شغّل `docker compose up -d`.
3. أرسل أي رسالة للبوت من حسابك، ثم افتح:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
   وانسخ الرقم الموجود في `"chat":{"id": ...}`.
4. في سلمى: **الإعدادات ← التنبيهات والربط**، ضع الرقم واضغط «رسالة اختبار».

## 9. ربط Loyverse (مراقبة فقط — لا يتغير شيء في Loyverse)

1. في Loyverse Back Office: **Settings ← Access tokens ← Add**. قد تحتاج إضافة Integrations حسب باقتك.
2. ضع المفتاح في `SALMA_LOYVERSE_TOKEN`، ثم شغّل `docker compose up -d`.
3. في سلمى: **الإعدادات ← التنبيهات والربط ← سحب آخر 90 يوماً**. تظهر لك أرقام المطاعم في Loyverse.
4. **الإعدادات ← المطاعم**: لكل مطعم ضع «رقم المطعم في Loyverse»، واجعل «مصدر المبيعات» = Loyverse. بعدها التقفيل الرقمي يقرأ المبيعات من Loyverse مباشرة.
5. سلمى تسحب من Loyverse كل 3 دقائق تلقائياً. أي مرتجع، أو فاتورة ملغاة، أو رقم فاتورة ناقص، أو بيع باسم Owner، يصلك تنبيه فوراً.
6. اختياري للتنبيه الأسرع: سجّل Webhook من نوع `receipts.update` في Loyverse على هذا الرابط:
   `https://salma.offcafe.ae/api/integrations/loyverse/webhook/<SALMA_LOYVERSE_WEBHOOK_SECRET>`

## 10. أجهزة المطاعم والموظفين

1. على كل جهاز كاشير: افتح الرابط ← «جهاز بيع (كاشير)» ← اختر المطعم ← تسجيل.
2. من جوالك: **الإعدادات ← الأجهزة ← اعتماد**.
3. **الإعدادات ← الموظفون**: أضف كل موظف برقم موظف ورقم سري خاص فيه، وحدد مطاعمه.
4. الموظف يدخل على جهاز الكاشير برقمه ورقمه السري. الشاشة تقفل تلقائياً بعد 15 دقيقة بدون استخدام.
5. **الإعدادات ← ماكينات البطاقة**: أضف ماكينات Network لكل مطعم.
6. **الإعدادات ← قائمة الاستهلاك**: أضف من يحق له الأكل بدون دفع، والمسموح اليومي لكل واحد.
7. **الإعدادات ← الصلاحيات**: امنح صلاحيات الموافقة لمن تريد، بالاسم والمطعم والحد الأقصى.

## 11. طابعة المطبخ (اختياري)

إذا طابعة المطبخ شبكية (LAN/Wi-Fi)، شغّل `tools/print_bridge.py` على جهاز صغير داخل المطعم، مثل Raspberry Pi. التعليمات مكتوبة في أول الملف.

بدون الجسر، **شاشة المطبخ** في سلمى تعرض كل الطلبات. افتحها على تابلت في المطبخ.

## 12. النسخ الاحتياطي والاسترجاع

- خدمة `backup` تأخذ نسخة مشفرة يومياً إلى `deploy/backups`، وتتأكد بعد كل نسخة أنها تُفتح.
- **انسخ المجلد خارج السيرفر** بشكل دوري، مثلاً بـ `rclone` إلى Google Drive أو S3.
- نسخة فورية: `docker compose exec backup sh /backup.sh once`
- اختبار الاسترجاع على قاعدة تجريبية:
  ```bash
  docker compose exec db createdb -U salma salma_restore_test
  docker compose exec -e PGDATABASE=salma_restore_test backup sh /restore.sh /backups/<اسم-الملف>.dump.enc
  ```

## 13. التحديث

```bash
cd /opt/salma && git pull && cd deploy && docker compose up -d --build
```

## 14. إذا صارت مشكلة

```bash
docker compose ps
docker compose logs --tail=100 app
```
