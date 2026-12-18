-- Demo company: a stationery and office supplies seller in Egypt. All names and numbers are made up.
-- The comments are part of the product: the assistant reads them to learn what each column and business term means.

CREATE TABLE customers (
  id         int PRIMARY KEY,
  name       text NOT NULL,
  city       text NOT NULL,
  segment    text NOT NULL CHECK (segment IN ('retail', 'business', 'government')),
  phone      text NOT NULL,
  created_at date NOT NULL
);
COMMENT ON TABLE customers IS 'Registered customers, including some who never ordered';
COMMENT ON COLUMN customers.name IS 'Customer name, in Arabic';
COMMENT ON COLUMN customers.city IS 'Stored values: ''القاهرة'' = Cairo, ''الجيزة'' = Giza, ''الإسكندرية'' = Alexandria, ''المنصورة'' = Mansoura, ''أسيوط'' = Assiut';
COMMENT ON COLUMN customers.segment IS 'Stored values: ''retail'' = أفراد, ''business'' = شركات, ''government'' = جهات حكومية';
COMMENT ON COLUMN customers.created_at IS 'Registration date';

CREATE TABLE products (
  id         int PRIMARY KEY,
  name       text NOT NULL,
  category   text NOT NULL,
  list_price numeric(10,2) NOT NULL,
  stock      int NOT NULL
);
COMMENT ON COLUMN products.name IS 'Product name, in Arabic';
COMMENT ON COLUMN products.category IS 'Stored values: ''ورق'' = paper, ''أقلام'' = pens, ''أثاث'' = furniture, ''إلكترونيات'' = electronics';
COMMENT ON COLUMN products.list_price IS 'Current price in EGP. For past sales use order_items.unit_price';
COMMENT ON COLUMN products.stock IS 'Units in the warehouse now. Low stock means fewer than 20 units';

CREATE TABLE orders (
  id          int PRIMARY KEY,
  customer_id int NOT NULL REFERENCES customers,
  order_date  date NOT NULL,
  status      text NOT NULL CHECK (status IN ('completed', 'cancelled', 'returned')),
  channel     text NOT NULL CHECK (channel IN ('branch', 'website', 'phone'))
);
COMMENT ON COLUMN orders.status IS 'Stored values: ''completed'' = مكتمل, ''cancelled'' = ملغي, ''returned'' = مرتجع';
COMMENT ON COLUMN orders.channel IS 'Where the order was placed. Stored values: ''branch'' = الفرع, ''website'' = الموقع, ''phone'' = التليفون';

CREATE TABLE order_items (
  order_id   int NOT NULL REFERENCES orders,
  product_id int NOT NULL REFERENCES products,
  quantity   int NOT NULL CHECK (quantity > 0),
  unit_price numeric(10,2) NOT NULL,
  PRIMARY KEY (order_id, product_id)
);
COMMENT ON TABLE order_items IS 'Products in each order. Sales (المبيعات), also called revenue, is the sum of quantity * unit_price over orders whose status is ''completed''';
COMMENT ON COLUMN order_items.unit_price IS 'Price in EGP at the time of the order';
