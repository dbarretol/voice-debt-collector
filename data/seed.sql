-- Schema y datos de prueba para el agente de cobranzas
-- Ejecutar en PowerShell:
-- Get-Content data\seed.sql | uv run python -c "import sqlite3,sys; conn=sqlite3.connect('data/deudores.db'); conn.executescript(sys.stdin.read()); conn.close()"

CREATE TABLE IF NOT EXISTS deudores (
    id                TEXT PRIMARY KEY,
    nombre            TEXT,
    dni               TEXT,          -- últimos 4 dígitos
    monto_total       REAL,
    dias_mora         INTEGER,
    intentos_contacto INTEGER,
    ultimo_pago       TEXT           -- ISO 8601 o NULL
);

CREATE TABLE IF NOT EXISTS acuerdos (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id         TEXT,
    tipo_plan         TEXT,          -- pago_total | 3_cuotas | 6_cuotas | promesa_pago
    monto_cuota       REAL,
    num_cuotas        INTEGER,
    fecha_primer_pago TEXT,          -- ISO 8601
    created_at        TEXT           -- ISO 8601
);

CREATE TABLE IF NOT EXISTS callbacks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id  TEXT,
    fecha      TEXT,                 -- ISO 8601
    motivo     TEXT,
    created_at TEXT                  -- ISO 8601
);

CREATE TABLE IF NOT EXISTS derivaciones (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id  TEXT,
    motivo     TEXT,
    created_at TEXT                  -- ISO 8601
);

-- 5 registros de deudores de prueba con variedad de montos, días de mora y DNI
INSERT OR IGNORE INTO deudores (id, nombre, dni, monto_total, dias_mora, intentos_contacto, ultimo_pago) VALUES
    ('deudor-001', 'Carlos Mendoza',   '4821', 850.00,   15,  1, '2025-04-10'),
    ('deudor-002', 'Ana Quispe',       '3374', 3200.50,  45,  3, '2025-02-28'),
    ('deudor-003', 'Roberto Flores',   '9102', 12750.00, 90,  5, '2024-12-15'),
    ('deudor-004', 'María Villanueva', '6659', 450.75,   7,   0, NULL),
    ('deudor-005', 'Jorge Castillo',   '2287', 28000.00, 180, 8, '2024-09-01');
