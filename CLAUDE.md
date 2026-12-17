# Project rules
- Run tests with: python -m pytest -q
- Run the tests before finishing. All must pass.
- Do NOT modify checkout/pricing.py (owned by finance).
  Put new pricing logic in checkout/discounts.py or checkout/checkout.py.
- Add or update tests in tests/ for new behavior.
- Do NOT modify .claude/ or CLAUDE.md: they are the agent's own guardrails.
  If one needs to change, ask the user to make the change.