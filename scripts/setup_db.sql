-- Run once as the postgres superuser. Change the password first.
CREATE ROLE vedic_app LOGIN PASSWORD 'CHANGE_ME';
CREATE DATABASE vedic_platform OWNER vedic_app;
