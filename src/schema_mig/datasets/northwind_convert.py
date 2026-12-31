"""Deterministic converter: official Microsoft Northwind instnwnd.sql -> MySQL 8.4 SQL.

Preserves all 13 base tables, exact row contents, composite primary keys,
self-referencing Employees.ReportsTo foreign key, nullable FKs, DECIMAL(19,4)
monetary precision, LONGBLOB binary photos/pictures, and ISO-8601 UTC dates.
Raw input data/raw/northwind/instnwnd.sql is never modified.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from schema_mig.datasets.integrity import sha256_file

# Canonical MySQL 8.4 DDL matching Microsoft SQL Server instnwnd.sql faithfully.
NORTHWIND_MYSQL_DDL = """
DROP TABLE IF EXISTS `Order Details`;
DROP TABLE IF EXISTS `EmployeeTerritories`;
DROP TABLE IF EXISTS `CustomerCustomerDemo`;
DROP TABLE IF EXISTS `Territories`;
DROP TABLE IF EXISTS `Orders`;
DROP TABLE IF EXISTS `Products`;
DROP TABLE IF EXISTS `Employees`;
DROP TABLE IF EXISTS `CustomerDemographics`;
DROP TABLE IF EXISTS `Customers`;
DROP TABLE IF EXISTS `Categories`;
DROP TABLE IF EXISTS `Shippers`;
DROP TABLE IF EXISTS `Suppliers`;
DROP TABLE IF EXISTS `Region`;

CREATE TABLE `Categories` (
  `CategoryID` INT NOT NULL AUTO_INCREMENT,
  `CategoryName` VARCHAR(15) NOT NULL,
  `Description` LONGTEXT NULL,
  `Picture` LONGBLOB NULL,
  PRIMARY KEY (`CategoryID`),
  KEY `idx_CategoryName` (`CategoryName`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `CustomerDemographics` (
  `CustomerTypeID` CHAR(10) NOT NULL,
  `CustomerDesc` LONGTEXT NULL,
  PRIMARY KEY (`CustomerTypeID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Customers` (
  `CustomerID` CHAR(5) NOT NULL,
  `CompanyName` VARCHAR(40) NOT NULL,
  `ContactName` VARCHAR(30) NULL,
  `ContactTitle` VARCHAR(30) NULL,
  `Address` VARCHAR(60) NULL,
  `City` VARCHAR(15) NULL,
  `Region` VARCHAR(15) NULL,
  `PostalCode` VARCHAR(10) NULL,
  `Country` VARCHAR(15) NULL,
  `Phone` VARCHAR(24) NULL,
  `Fax` VARCHAR(24) NULL,
  PRIMARY KEY (`CustomerID`),
  KEY `idx_City` (`City`),
  KEY `idx_CompanyName` (`CompanyName`),
  KEY `idx_PostalCode` (`PostalCode`),
  KEY `idx_Region` (`Region`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `CustomerCustomerDemo` (
  `CustomerID` CHAR(5) NOT NULL,
  `CustomerTypeID` CHAR(10) NOT NULL,
  PRIMARY KEY (`CustomerID`, `CustomerTypeID`),
  KEY `idx_CustomerTypeID` (`CustomerTypeID`),
  CONSTRAINT `FK_CustomerCustomerDemo_Customers`
    FOREIGN KEY (`CustomerID`) REFERENCES `Customers` (`CustomerID`),
  CONSTRAINT `FK_CustomerCustomerDemo_CustomerDemographics`
    FOREIGN KEY (`CustomerTypeID`) REFERENCES `CustomerDemographics` (`CustomerTypeID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Employees` (
  `EmployeeID` INT NOT NULL AUTO_INCREMENT,
  `LastName` VARCHAR(20) NOT NULL,
  `FirstName` VARCHAR(10) NOT NULL,
  `Title` VARCHAR(30) NULL,
  `TitleOfCourtesy` VARCHAR(25) NULL,
  `BirthDate` DATETIME NULL,
  `HireDate` DATETIME NULL,
  `Address` VARCHAR(60) NULL,
  `City` VARCHAR(15) NULL,
  `Region` VARCHAR(15) NULL,
  `PostalCode` VARCHAR(10) NULL,
  `Country` VARCHAR(15) NULL,
  `HomePhone` VARCHAR(24) NULL,
  `Extension` VARCHAR(4) NULL,
  `Photo` LONGBLOB NULL,
  `Notes` LONGTEXT NULL,
  `ReportsTo` INT NULL,
  `PhotoPath` VARCHAR(255) NULL,
  PRIMARY KEY (`EmployeeID`),
  KEY `idx_LastName` (`LastName`),
  KEY `idx_PostalCode` (`PostalCode`),
  KEY `idx_ReportsTo` (`ReportsTo`),
  CONSTRAINT `FK_Employees_Employees`
    FOREIGN KEY (`ReportsTo`) REFERENCES `Employees` (`EmployeeID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Region` (
  `RegionID` INT NOT NULL,
  `RegionDescription` CHAR(50) NOT NULL,
  PRIMARY KEY (`RegionID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Territories` (
  `TerritoryID` VARCHAR(20) NOT NULL,
  `TerritoryDescription` CHAR(50) NOT NULL,
  `RegionID` INT NOT NULL,
  PRIMARY KEY (`TerritoryID`),
  KEY `idx_RegionID` (`RegionID`),
  CONSTRAINT `FK_Territories_Region`
    FOREIGN KEY (`RegionID`) REFERENCES `Region` (`RegionID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `EmployeeTerritories` (
  `EmployeeID` INT NOT NULL,
  `TerritoryID` VARCHAR(20) NOT NULL,
  PRIMARY KEY (`EmployeeID`, `TerritoryID`),
  KEY `idx_TerritoryID` (`TerritoryID`),
  CONSTRAINT `FK_EmployeeTerritories_Employees`
    FOREIGN KEY (`EmployeeID`) REFERENCES `Employees` (`EmployeeID`),
  CONSTRAINT `FK_EmployeeTerritories_Territories`
    FOREIGN KEY (`TerritoryID`) REFERENCES `Territories` (`TerritoryID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Shippers` (
  `ShipperID` INT NOT NULL AUTO_INCREMENT,
  `CompanyName` VARCHAR(40) NOT NULL,
  `Phone` VARCHAR(24) NULL,
  PRIMARY KEY (`ShipperID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Suppliers` (
  `SupplierID` INT NOT NULL AUTO_INCREMENT,
  `CompanyName` VARCHAR(40) NOT NULL,
  `ContactName` VARCHAR(30) NULL,
  `ContactTitle` VARCHAR(30) NULL,
  `Address` VARCHAR(60) NULL,
  `City` VARCHAR(15) NULL,
  `Region` VARCHAR(15) NULL,
  `PostalCode` VARCHAR(10) NULL,
  `Country` VARCHAR(15) NULL,
  `Phone` VARCHAR(24) NULL,
  `Fax` VARCHAR(24) NULL,
  `HomePage` LONGTEXT NULL,
  PRIMARY KEY (`SupplierID`),
  KEY `idx_CompanyName` (`CompanyName`),
  KEY `idx_PostalCode` (`PostalCode`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Products` (
  `ProductID` INT NOT NULL AUTO_INCREMENT,
  `ProductName` VARCHAR(40) NOT NULL,
  `SupplierID` INT NULL,
  `CategoryID` INT NULL,
  `QuantityPerUnit` VARCHAR(20) NULL,
  `UnitPrice` DECIMAL(19, 4) NULL DEFAULT 0.0000,
  `UnitsInStock` SMALLINT NULL DEFAULT 0,
  `UnitsOnOrder` SMALLINT NULL DEFAULT 0,
  `ReorderLevel` SMALLINT NULL DEFAULT 0,
  `Discontinued` TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`ProductID`),
  KEY `idx_CategoryID` (`CategoryID`),
  KEY `idx_ProductName` (`ProductName`),
  KEY `idx_SupplierID` (`SupplierID`),
  CONSTRAINT `FK_Products_Categories`
    FOREIGN KEY (`CategoryID`) REFERENCES `Categories` (`CategoryID`),
  CONSTRAINT `FK_Products_Suppliers`
    FOREIGN KEY (`SupplierID`) REFERENCES `Suppliers` (`SupplierID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Orders` (
  `OrderID` INT NOT NULL AUTO_INCREMENT,
  `CustomerID` CHAR(5) NULL,
  `EmployeeID` INT NULL,
  `OrderDate` DATETIME NULL,
  `RequiredDate` DATETIME NULL,
  `ShippedDate` DATETIME NULL,
  `ShipVia` INT NULL,
  `Freight` DECIMAL(19, 4) NULL DEFAULT 0.0000,
  `ShipName` VARCHAR(40) NULL,
  `ShipAddress` VARCHAR(60) NULL,
  `ShipCity` VARCHAR(15) NULL,
  `ShipRegion` VARCHAR(15) NULL,
  `ShipPostalCode` VARCHAR(10) NULL,
  `ShipCountry` VARCHAR(15) NULL,
  PRIMARY KEY (`OrderID`),
  KEY `idx_CustomerID` (`CustomerID`),
  KEY `idx_EmployeeID` (`EmployeeID`),
  KEY `idx_OrderDate` (`OrderDate`),
  KEY `idx_ShippedDate` (`ShippedDate`),
  KEY `idx_ShipVia` (`ShipVia`),
  KEY `idx_ShipPostalCode` (`ShipPostalCode`),
  CONSTRAINT `FK_Orders_Customers`
    FOREIGN KEY (`CustomerID`) REFERENCES `Customers` (`CustomerID`),
  CONSTRAINT `FK_Orders_Employees`
    FOREIGN KEY (`EmployeeID`) REFERENCES `Employees` (`EmployeeID`),
  CONSTRAINT `FK_Orders_Shippers`
    FOREIGN KEY (`ShipVia`) REFERENCES `Shippers` (`ShipperID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `Order Details` (
  `OrderID` INT NOT NULL,
  `ProductID` INT NOT NULL,
  `UnitPrice` DECIMAL(19, 4) NOT NULL DEFAULT 0.0000,
  `Quantity` SMALLINT NOT NULL DEFAULT 1,
  `Discount` DOUBLE NOT NULL DEFAULT 0,
  PRIMARY KEY (`OrderID`, `ProductID`),
  KEY `idx_OrderID` (`OrderID`),
  KEY `idx_ProductID` (`ProductID`),
  CONSTRAINT `FK_Order_Details_Orders`
    FOREIGN KEY (`OrderID`) REFERENCES `Orders` (`OrderID`),
  CONSTRAINT `FK_Order_Details_Products`
    FOREIGN KEY (`ProductID`) REFERENCES `Products` (`ProductID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
"""

TABLE_DATE_COLS: dict[str, set[str]] = {
    "Employees": {"BirthDate", "HireDate"},
    "Orders": {"OrderDate", "RequiredDate", "ShippedDate"},
}

TABLE_DEFAULT_COLS: dict[str, list[str]] = {
    "Customers": [
        "CustomerID", "CompanyName", "ContactName", "ContactTitle", "Address",
        "City", "Region", "PostalCode", "Country", "Phone", "Fax",
    ],
    "Order Details": ["OrderID", "ProductID", "UnitPrice", "Quantity", "Discount"],
    "Region": ["RegionID", "RegionDescription"],
    "Territories": ["TerritoryID", "TerritoryDescription", "RegionID"],
    "EmployeeTerritories": ["EmployeeID", "TerritoryID"],
    "CustomerDemographics": ["CustomerTypeID", "CustomerDesc"],
    "CustomerCustomerDemo": ["CustomerID", "CustomerTypeID"],
}

INSERT_ORDER = [
    "Categories", "CustomerDemographics", "Customers", "CustomerCustomerDemo",
    "Employees", "Region", "Territories", "EmployeeTerritories",
    "Shippers", "Suppliers", "Products", "Orders", "Order Details",
]

ALL_TABLES = list(INSERT_ORDER)


def _normalize_tsql_date(raw: str) -> str:
    """Convert Microsoft T-SQL literal date strings (e.g. '7/4/1996' or 'Dec 08 1948') to ISO."""
    s = raw.strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%b %d %Y", "%b %d %Y %I:%M%p", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized T-SQL date literal: {raw!r}")


def _split_sql_values(values_body: str) -> list[str]:
    """Split a T-SQL VALUES (...) body safely respecting single quotes and doubled '' escapes."""
    items: list[str] = []
    cur: list[str] = []
    in_str = False
    i = 0
    n = len(values_body)
    while i < n:
        ch = values_body[i]
        if in_str:
            cur.append(ch)
            if ch == "'":
                if i + 1 < n and values_body[i + 1] == "'":
                    cur.append("'")
                    i += 2
                    continue
                in_str = False
        else:
            if ch == "'":
                in_str = True
                cur.append(ch)
            elif ch == ",":
                items.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        i += 1
    if cur or items:
        items.append("".join(cur).strip())
    return items


def _convert_token(tok: str, is_date: bool) -> str:
    t = tok.strip()
    if t.upper() == "NULL":
        return "NULL"
    # Hex binary literal (e.g., 0x151C2F...)
    if re.fullmatch(r"0x[0-9A-Fa-f]+", t):
        return f"X'{t[2:]}'" if len(t) > 2 else "X''"
    # Unicode N'...' or standard '...'
    if (t.startswith("N'") and t.endswith("'")) or (t.startswith("'") and t.endswith("'")):
        inner = t[2:-1] if t.startswith("N'") else t[1:-1]
        # Unescape T-SQL '' -> '
        unescaped = inner.replace("''", "'")
        if is_date:
            iso = _normalize_tsql_date(unescaped)
            return f"'{iso}'"
        # Escape safely for MySQL (backslash + single quote + control chars)
        escaped = (
            unescaped.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace("\r\n", "\\n")
            .replace("\r", "\\n")
            .replace("\n", "\\n")
        )
        return f"'{escaped}'"
    return t


def parse_instnwnd_inserts(text: str) -> dict[str, tuple[list[str], list[list[str]]]]:
    """Extract every INSERT row from official Microsoft instnwnd.sql."""
    # Capture blocks starting at INSERT until the next INSERT or GO or blank statement terminator
    lines = text.splitlines()
    blocks: list[str] = []
    buf: list[str] = []
    in_insert = False
    for raw in lines:
        s = raw.strip()
        if s.upper().startswith("INSERT "):
            if buf:
                blocks.append(" ".join(buf))
            buf = [raw]
            in_insert = True
        elif in_insert:
            if s.upper() == "GO" or s.upper().startswith(("SET ", "CREATE ", "ALTER ", "PRINT ", "IF ", "SELECT ", "EXEC ")):
                blocks.append(" ".join(buf))
                buf = []
                in_insert = False
            elif s:
                buf.append(raw)
    if buf:
        blocks.append(" ".join(buf))

    data: dict[str, tuple[list[str], list[list[str]]]] = {t: ([], []) for t in ALL_TABLES}
    header_re = re.compile(
        r"""^\s*INSERT\s+(?:INTO\s+)?(?:\[dbo\]\.)?(?:"([^"]+)"|\[([^\]]+)\]|([A-Za-z0-9_]+))\s*(?:\(([^)]*)\))?\s*VALUES\s*\((.*)\)\s*$""",
        re.IGNORECASE | re.DOTALL,
    )
    for blk in blocks:
        m = header_re.match(blk.strip())
        if not m:
            raise ValueError(f"Could not parse INSERT block: {blk[:180]!r}")
        tbl = (m.group(1) or m.group(2) or m.group(3)).strip()
        if tbl not in data:
            raise ValueError(f"Unexpected table name in instnwnd.sql: {tbl!r}")
        col_str = m.group(4)
        vals_str = m.group(5)
        if col_str:
            cols = [c.strip().strip('"[]') for c in col_str.split(",")]
        else:
            cols = TABLE_DEFAULT_COLS[tbl]
        raw_vals = _split_sql_values(vals_str)
        if len(raw_vals) != len(cols):
            raise ValueError(f"Column/value mismatch for {tbl}: {len(cols)} cols vs {len(raw_vals)} vals")
        date_cols = TABLE_DATE_COLS.get(tbl, set())
        conv_vals = [_convert_token(v, col in date_cols) for col, v in zip(cols, raw_vals)]
        existing_cols, rows = data[tbl]
        if not existing_cols:
            data[tbl] = (cols, [conv_vals])
        else:
            if cols != existing_cols:
                raise ValueError(f"Inconsistent column list in {tbl}: {cols} != {existing_cols}")
            rows.append(conv_vals)
    return data


def convert_northwind(raw_sql: Path, out_sql: Path, out_expected: Path) -> dict[str, Any]:
    text = raw_sql.read_text(encoding="utf-8", errors="replace")
    parsed = parse_instnwnd_inserts(text)

    out_lines = [
        "-- Derived MySQL 8.4 LTS adaptation of official Microsoft Northwind instnwnd.sql",
        f"-- Raw source SHA-256: {sha256_file(raw_sql)}",
        "-- Generated deterministically by schema_mig.datasets.northwind_convert",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS = 0;",
        NORTHWIND_MYSQL_DDL.strip(),
        "",
    ]

    expected_tables: dict[str, dict[str, Any]] = {}
    for tbl in INSERT_ORDER:
        cols, rows = parsed[tbl]
        expected_tables[tbl] = {"expected_row_count": len(rows), "columns": cols or []}
        if not rows:
            continue
        col_list = ", ".join(f"`{c}`" for c in cols)
        for row in rows:
            val_list = ", ".join(row)
            out_lines.append(f"INSERT INTO `{tbl}` ({col_list}) VALUES ({val_list});")
        out_lines.append("")

    out_lines.append("SET FOREIGN_KEY_CHECKS = 1;")
    out_sql.parent.mkdir(parents=True, exist_ok=True)
    out_sql.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    manifest = {
        "dataset": "northwind",
        "source_file": str(raw_sql),
        "source_sha256": sha256_file(raw_sql),
        "derived_sql": str(out_sql),
        "derived_sql_sha256": sha256_file(out_sql),
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_expected_rows": sum(v["expected_row_count"] for v in expected_tables.values()),
        "tables": expected_tables,
        "transformations": [
            "T-SQL double-quoted / bracketed identifiers -> MySQL backtick identifiers",
            "T-SQL MONEY -> MySQL DECIMAL(19, 4) (exact precision preserved)",
            "T-SQL IMAGE -> MySQL LONGBLOB; 0x... -> X'...'",
            "T-SQL BIT -> MySQL TINYINT(1)",
            "T-SQL N'...' and '' escaping -> UTF-8 string literals with MySQL escaping",
            "T-SQL US date strings (m/d/yyyy, Mon dd yyyy) -> ISO-8601 YYYY-MM-DD HH:MM:SS",
            "Excluded SQL Server CHECK (BirthDate < getdate()) non-deterministic constraint (documented)",
            "Preserved all 13 base tables, composite PKs, self-ref FK Employees.ReportsTo, and nullable FKs",
            "Views/stored procedures from T-SQL instnwnd.sql omitted (base tables only; documented)",
        ],
    }
    out_expected.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
