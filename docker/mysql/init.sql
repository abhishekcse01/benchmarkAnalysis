-- One database per framework, on one MySQL 8.4 server. Runs are sequential,
-- so the two apps never share the server at the same time.
CREATE DATABASE IF NOT EXISTS chirper_rust;
CREATE DATABASE IF NOT EXISTS chirper_php;
