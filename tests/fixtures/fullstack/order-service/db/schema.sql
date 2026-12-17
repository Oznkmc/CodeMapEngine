-- order-service şeması (Flyway V1)
CREATE TABLE customer (
    id        BIGINT PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL
);

CREATE TABLE orders (
    id           BIGINT PRIMARY KEY,
    customer_id  BIGINT REFERENCES customer (id),
    total_amount DECIMAL(10, 2),
    status       VARCHAR(20) DEFAULT 'NEW'
);

CREATE TABLE order_line (
    id       BIGINT PRIMARY KEY,
    order_id BIGINT,
    quantity INT
);

ALTER TABLE order_line ADD CONSTRAINT fk_line_order FOREIGN KEY (order_id) REFERENCES orders (id);

INSERT INTO customer (id, full_name) VALUES (1, 'Demo');
