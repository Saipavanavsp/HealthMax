-- Runs once when the Postgres volume is first initialised.
-- Separate database for the automated test suite so tests never touch dev data.
CREATE DATABASE healthmax_test;
