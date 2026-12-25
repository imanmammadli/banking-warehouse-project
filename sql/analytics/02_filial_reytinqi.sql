-- Filiallar: dövriyyə, komissiya gəliri və ümumi dövriyyədə pay
SELECT branch_name AS filial, branch_region AS region,
       uniqExact(customer_id) AS aktiv_musteri,
       sum(amount_azn) AS dovriyye_azn,
       sum(fee_azn) AS komissiya_azn,
       round(100 * toFloat64(dovriyye_azn) / toFloat64(sum(dovriyye_azn) OVER ()), 1) AS pay_faiz
FROM dwh.v_transactions
WHERE status = 'completed'
GROUP BY filial, region
ORDER BY dovriyye_azn DESC;
