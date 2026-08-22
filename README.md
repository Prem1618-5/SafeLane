# 🛡️ SafeLane — AI-Powered Pre-Deployment Risk Gate

> **"Tests pass" is not the same thing as "safe to ship."**

SafeLane is the **Change Assurance Fabric** for GitHub pull requests. It acts as an autonomous senior engineer that reviews every pull request across 4 independent evidence modules to calculate a **Deployment Confidence Score (0–100)** before deployment.

---

## ⚡ Key Capabilities

- **Change Intelligence:** Scans code diffs for deleted retry logic, stripped error-handling, schema drops, and security leaks.
- **Incident Memory:** Correlates touched files against past production incidents.
- **Verification Readiness:** Detects missing or deleted test files and triggers automated generation.
- **Release Context:** Analyzes deployment timing risks (weekends, fringe hours, holidays).
- **Fixed-Template GitHub Publisher:** Deterministic gate that comments directly on pull requests and blocks risky merges.

---

## 🚀 Getting Started

```bash
# Clone the repository
git clone https://github.com/Prem1618-5/SafeLane.git
cd SafeLane

# Install dependencies
pip install -r requirements.txt

# Run test suite
pytest -v
```
