-- Ödənilməmiş kredit ödənişləri gecikmə müddətinə görə
SELECT multiIf(days_late <= 30, '1-30 gün', days_late <= 90, '31-90 gün', '90+ gün') AS gecikme,
       loan_type AS kredit_novu,
       uniqExact(loan_id) AS kredit_sayi,
       count() AS odenis_sayi,
       sum(scheduled_amount) AS gecikmis_mebleg_azn
FROM dwh.v_loan_payments
WHERE payment_status = 'gecikmədə'
GROUP BY gecikme, kredit_novu
ORDER BY gecikme, kredit_novu;
