FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY formscout ./formscout
RUN pip install --no-cache-dir .

# MCP server over stdio (find_contact_form / scan_domains / audit_website)
CMD ["formscout", "mcp"]
