# Bank data layihəsi: PostgreSQL → ClickHouse

Bank OLTP bazası, sintetik data generatoru, star schema şəklində OLAP bazası və aralarında hər saat işləyən Airflow pipeline-ı.

```
generator ──► PostgreSQL ──► Airflow (extract + maskalama) ──► ClickHouse staging ──► dwh (star schema) ──► Superset
              OLTP, 3NF                                                                SCD2, fact-lar        dashboard
```

## Başlamaq

Yalnız Docker Desktop lazımdır. Bütün əmrlər layihə qovluğunda işə salınır.

1. `.env` faylı yoxdursa, `.env.example`-dan köçür və parolları dəyiş (parollarda yalnız hərf və rəqəm istifadə et).
2. Servisləri qaldır:
   ```
   docker compose up -d --build
   ```
3. Data yarat (tranzaksiya sayını özün seçirsən):
   ```
   docker compose exec airflow-scheduler python -m generator seed --transactions 100000
   ```
4. Növbəti saatı gözlə və ya http://localhost:8080 ünvanında `banking_etl` DAG-ını işə sal.

| Nə | Ünvan | İstifadəçi və parol (`.env`) |
|---|---|---|
| Airflow | http://localhost:8080 | `AIRFLOW_ADMIN_*` |
| Superset dashboard | http://localhost:8088/superset/dashboard/bank/ | `SUPERSET_ADMIN_*` |
| PostgreSQL | localhost:5432, baza `bank` | `OLTP_*` |
| ClickHouse | http://localhost:8123/play | `CLICKHOUSE_*` |

Dayandırmaq: `docker compose stop`, yenidən başlatmaq: `docker compose up -d --no-recreate`. Data Docker volume-larında qalır.
`docker compose down -v` isə **bütün datanı silir**.

Sadə `docker compose up -d` bu kompüterdə heç nə dəyişməyəndə də konteynerləri yenidən yaradır. Data itmir, amma servislər təxminən 1-2 dəqiqə
əlçatmaz olur, ona görə onu yalnız `.env` və ya `docker-compose.yml` dəyişəndə, ETL işləməyən vaxt istifadə et.

## Data yaratmaq

| Əmr (`docker compose exec airflow-scheduler python -m generator ...`) | Nə edir |
|---|---|
| `seed --transactions N` | Boş bazanı 2 illik tarixçə ilə doldurur, dəqiq N tranzaksiya sətri |
| `seed --transactions N --reset` | **Mövcud datanı silir** və yenidən doldurur |
| `simulate --transactions N` | Yeni tranzaksiyalar və müştərilər əlavə edir, seqment, şəhər və statusları dəyişir |
| `check` | Balansların, köçürmə cütlərinin və tarixlərin uyğunluğunu yoxlayır |

`seed` üçün `--customers`, `--accounts`, `--loans` da vermək olar. Verilməsə, N-ə görə hesablanır.
Eyni işləri Airflow-da `banking_generate_data` DAG-ının formasından da görmək olar.

## OLTP sxemi

```
currencies ─< exchange_rates        branches ─< customers ─< accounts ─< cards
merchants, transaction_types                         │           └──< transactions
                                                     └──< loans ─< loan_payments
```

## Star schema (`dwh`)

| Cədvəl | Növ | Bir sətir nədir |
|---|---|---|
| `fact_transactions` | fact | Bir tranzaksiya (köçürmə iki sətirdir: çıxan və daxil olan) |
| `fact_loan_payments` | fact | Bir kredit ödənişi |
| `dim_customer`, `dim_account` | SCD Type 2 | Müştərinin / hesabın bir versiyası (`valid_from`, `valid_to`, `is_current`) |
| `dim_branch`, `dim_card`, `dim_merchant`, `dim_loan`, `dim_transaction_type`, `dim_currency` | SCD Type 1 | Yalnız son vəziyyət |
| `dim_date` | statik | Bir gün, 2015-2050 |

Sorğuları `dwh.v_transactions` və `dwh.v_loan_payments` view-larından yaz. Əsas cədvəllər `ReplacingMergeTree`-dir:
birbaşa oxusan, `FINAL` əlavə etməlisən, yoxsa köhnə versiyalar da sayıla bilər.

Hazır sorğular `sql/analytics/` qovluğundadır. `03_scd2_seqment_tesiri.sql` SCD2-nin nəyə lazım olduğunu göstərir.

## ETL necə işləyir

- **Full və incremental.** İlk run hər şeyi oxuyur. Sonrakılar yalnız `updated_at` sahəsi son watermark-dan (5 dəqiqə ehtiyatla) yeni olan sətirləri oxuyur.
- **Təkrar işə salmaq təhlükəsizdir.** Watermark yalnız bütün yoxlamalar keçəndən sonra irəliləyir, təkrar yüklənən sətir dublikat yaratmır.
- **Cədvəl.** `.env`-də `ETL_SCHEDULE` dəyərini dəyiş (`@daily`, `*/10 * * * *` və s.), sonra `docker compose up -d`.
- **Tam yenidən yükləmə.** `banking_etl`-i işə salanda `full_refresh` seç. SCD2 tarixçəsi qorunur.
- **`seed --reset`-dən sonra** ETL mənbənin dəyişdiyini özü görür və DWH-i təmizləyib sıfırdan yükləyir.

### Şəxsi məlumatlar

PostgreSQL-də açıq saxlanılır. ClickHouse-a, o cümlədən staging-ə, açıq şəkildə yazılmır:

| Sahə | ClickHouse-da |
|---|---|
| FIN, email | HMAC-SHA256 hash (açar: `PII_HMAC_KEY`) |
| Ad, soyad | `İ*** M***` |
| Telefon, kart, hesab nömrəsi | `**** 1234` |
| Doğum tarixi | yalnız il |
| Ünvan | yalnız şəhər |

`PII_HMAC_KEY` dəyişsə, bütün müştərilərin hash-i dəyişər. Onu itirmə və dəyişdirmə.

### Keyfiyyət yoxlamaları

Hər run-ın sonunda 19 yoxlama işləyir: OLTP və OLAP arasında say və məbləğ uyğunluğu, unikallıq, dimension-u tapılmayan sətirlər,
SCD2 zəncirinin bütövlüyü və açıq şəxsi məlumat axtarışı. Biri uğursuz olsa, DAG qırmızı olur və watermark irəliləmir.

```sql
SELECT * FROM etl.dq_results ORDER BY checked_at DESC LIMIT 19;
```

## Testlər

```
docker compose exec airflow-scheduler python -m pytest -p no:cacheprovider tests
```

SCD2 testləri ClickHouse-da müvəqqəti `test_dwh` və `test_staging` bazaları yaradıb silir, əsas dataya toxunmur.

## Bilinən məhdudiyyətlər

- Müştəri iki ETL run-ı arasında bir neçə dəfə dəyişsə, yalnız son vəziyyət versiya olur. Hər dəyişikliyi tutmaq üçün CDC lazımdır.
- Mənbədən silinən sətir OLAP-dan silinmir. Ona görə OLTP-də sətir silmək əvəzinə status dəyişdirilir.
- `sql/oltp` və `sql/olap` skriptləri yalnız boş volume-da işləyir. Sonradan sxemi dəyişsən, `ALTER`-i bazada özün icra etməlisən.
- Layihə lokal istifadə üçündür: portlar yalnız `localhost`-a açıqdır, HTTPS yoxdur.
