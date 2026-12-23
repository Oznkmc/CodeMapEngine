"""CodeMap MCP sunucusunu başlatır (bkz. backend/app/mcp_server.py).

Ajanlar sunucuyu kendi proje klasörlerinden çalıştırır; bu dosya tam yoluyla
çağrılabildiği için ``backend`` paketi her yerden bulunur.
"""

from backend.app.mcp_server import main

if __name__ == "__main__":
    main()
