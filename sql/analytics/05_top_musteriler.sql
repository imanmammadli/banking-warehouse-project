-- Çıxan əməliyyatlar üzrə ən aktiv 10 müştəri (şəxsi məlumat maskalanıb)
SELECT t.customer_id AS musteri_id, c.name_masked AS ad, c.segment AS seqment, c.city AS seher,
       count() AS emeliyyat_sayi, sum(t.amount_azn) AS xerc_azn
FROM dwh.v_transactions AS t
JOIN (SELECT * FROM dwh.dim_customer FINAL WHERE is_current = 1) AS c ON t.customer_id = c.customer_id
WHERE t.status = 'completed' AND t.direction = 'D'
GROUP BY musteri_id, ad, seqment, seher
ORDER BY xerc_azn DESC
LIMIT 10;
