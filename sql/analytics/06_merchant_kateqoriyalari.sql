-- Kartla ödənişlər: kateqoriya üzrə orta çek və həftəsonu payı
SELECT merchant_category AS kateqoriya, count() AS odenis_sayi,
       sum(amount_azn) AS cemi_azn,
       round(avg(amount_azn), 2) AS orta_cek_azn,
       round(100 * avg(d.is_weekend), 1) AS heftesonu_faiz
FROM dwh.v_transactions AS t
JOIN dwh.dim_date AS d ON t.date_key = d.date_key
WHERE transaction_type = 'CARD_PURCHASE' AND status = 'completed'
GROUP BY kateqoriya
ORDER BY cemi_azn DESC;
