-- Made-up data. setseed() makes every fresh database identical.
SELECT setseed(0.42);

INSERT INTO products VALUES
  (1,  'ورق طباعة A4',       'ورق',         220,   340),
  (2,  'دفتر ملاحظات',        'ورق',         65,    510),
  (3,  'ورق ملاحظات لاصق',   'ورق',         40,    12),
  (4,  'قلم حبر جاف',         'أقلام',       12,    1800),
  (5,  'قلم تخطيط',           'أقلام',       35,    15),
  (6,  'طقم أقلام ألوان',     'أقلام',       150,   95),
  (7,  'كرسي مكتب',           'أثاث',        4200,  28),
  (8,  'مكتب خشب',            'أثاث',        7800,  9),
  (9,  'خزانة ملفات',         'أثاث',        3600,  22),
  (10, 'طابعة ليزر',          'إلكترونيات',  9500,  17),
  (11, 'آلة حاسبة',           'إلكترونيات',  380,   140),
  (12, 'جهاز تمزيق ورق',      'إلكترونيات',  2900,  31),
  (13, 'سبورة ذكية',          'إلكترونيات',  26000, 4);  -- never sold

INSERT INTO customers
SELECT i,
       CASE
         WHEN i <= 24 THEN (ARRAY['شركة','مؤسسة','مكتب'])[1 + i % 3] || ' ' ||
              (ARRAY['النيل','الأهرام','الدلتا','الواحة','المنارة','الفجر','الصفا','النور'])[1 + i % 8]
         WHEN i <= 32 THEN (ARRAY['مدرسة','مكتبة'])[1 + i % 2] || ' ' ||
              (ARRAY['طلعت حرب','طه حسين','أحمد شوقي','نجيب محفوظ'])[1 + (i / 2) % 4] || ' العامة'
         ELSE (ARRAY['أحمد','منى','كريم','سارة','يوسف','هدى','مينا','ليلى'])[1 + i % 8] || ' ' ||
              (ARRAY['حسن','عادل','فؤاد','سمير','جرجس','منصور','شريف'])[1 + i % 7]
       END,
       (ARRAY['القاهرة','القاهرة','القاهرة','الجيزة','الجيزة','الإسكندرية','الإسكندرية','المنصورة','أسيوط'])[1 + floor(random() * 9)::int],
       CASE WHEN i <= 24 THEN 'business' WHEN i <= 32 THEN 'government' ELSE 'retail' END,
       '0100' || lpad(i::text, 7, '0'),
       date '2024-01-01' + floor(random() * 366)::int
FROM generate_series(1, 80) i;

-- Customers 75 to 80 never order. September and October (back to school) get extra orders.
INSERT INTO orders
SELECT row_number() OVER (ORDER BY d, r), customer_id, d,
       CASE WHEN s < 0.86 THEN 'completed' WHEN s < 0.95 THEN 'cancelled' ELSE 'returned' END,
       CASE WHEN c < 0.45 THEN 'branch' WHEN c < 0.80 THEN 'website' ELSE 'phone' END
FROM (
  SELECT 1 + floor(random() * 74)::int AS customer_id,
         CASE WHEN i <= 1250 THEN date '2025-01-01' + floor(random() * 700)::int
              ELSE make_date(2025 + i % 2, 9, 1) + floor(random() * 61)::int END AS d,
         random() AS s, random() AS c, random() AS r
  FROM generate_series(1, 1500) i
) o;

-- One to four different products per order. Cheap products sell in larger quantities, and 2025 prices were 10% lower.
INSERT INTO order_items
SELECT o.id, p.id,
       CASE WHEN p.list_price < 500 THEN 1 + floor(random() * 30)::int ELSE 1 + floor(random() * 3)::int END,
       round(p.list_price * CASE WHEN o.order_date < '2026-01-01' THEN 0.9 ELSE 1 END, 2)
FROM (SELECT *, 1 + floor(random() * 4)::int AS item_count FROM orders) o
CROSS JOIN LATERAL (
  SELECT id, list_price FROM products WHERE id <= 12 AND o.id > 0 ORDER BY random() LIMIT o.item_count
) p;
