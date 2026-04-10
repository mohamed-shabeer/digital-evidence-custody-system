# Digital Evidence Custody System

## Demo
<p align="center">
  <img src="custody.png" width="900"/>
</p>

---

## Overview
A Python-based system for tracking digital evidence through a secure, tamper-resistant chain-of-custody workflow.

This project simulates real-world forensic handling of digital evidence, ensuring integrity, traceability, and compliance with legal standards.

---

## Features
- SHA-256 hashing for file integrity verification  
- Immutable append-only custody chain  
- Tamper detection via chained hash validation  
- Full evidence lifecycle tracking (retrieve, transfer, store, seal)  
- JSON export for legal submission  
- Storage location management  
- Duplicate evidence tracking with hash validation  

---

## Tech Stack
- Python  
- hashlib  
- JSON  
- File system operations  

---

## File Structure
```bash
custody_engine.py
