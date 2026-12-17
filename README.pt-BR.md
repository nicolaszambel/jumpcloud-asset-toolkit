# JumpCloud Asset Toolkit (Servidor MCP + Importador de Etiquetas com IA)

> 🇺🇸 **[Read in English (README.md)](README.md)**

Toolkit em Python **sem dependências externas** para o **JumpCloud Asset Management** (`devices` e `accessories`), criado para eliminar cadastro braçal em operações de TI / Infraestrutura:

1. **Cadastro de Etiquetas por Foto (`import_assets.py` + Skill de IA):** Tire uma foto de várias caixas/etiquetas de equipamentos de uma vez (notebooks, monitores, celulares com IMEI, docks, YubiKeys), deixe um agente multimodal extrair seriais e modelos e cadastre/atualize tudo direto na API oficial do JumpCloud (`x-api-key`) em ~2 segundos — sem abrir navegador.
2. **Servidor MCP do JumpCloud (`mcp_server.py`):** Servidor Model Context Protocol (JSON-RPC 2.0 via `stdio`) compatível com Claude Desktop, Cursor, Windsurf, VS Code e Antigravity para consultar, criar, atualizar e cruzar **Ativos**, **Máquinas com Agente (`systems`)**, **Usuários** e **Locations** conversando em linguagem natural.

---

## Destaques Técnicos

- **Zero Dependências (`stdlib` pura):** Roda em qualquer Python 3.10+ sem precisar instalar pacotes externos (`pip install`), facilitando auditoria de segurança em ambientes corporativos.
- **Descoberta Automática de `fieldConfigId`:** A API v2 do JumpCloud Asset Management usa IDs de configuração de campos próprios de cada tenant. O cliente descobre os IDs automaticamente via API (com suporte a override em `config.json`).
- **Atualização Parcial Segura (`PUT` com Merge):** Evita apagar campos já preenchidos ao editar um ativo existente, mesclando os campos editáveis antes do `PUT`.
- **Idempotência e Padronização de Patrimônio:**
  - Aplica prefixos configuráveis por categoria (`CORP-`, `MNT-`, `DCK-`, `HUB-`, `YBK`, etc. em `config.json`).
  - Padroniza seriais de YubiKey com 8 dígitos (`YBK01234567`).
  - Suporta numeração sequencial (`CHG-001`, `HUB-002`) para itens sem número de série de fábrica (fontes, cabos, adaptadores).
- **Suporte Multi-Tenant / MSP:** Aceita `JUMPCLOUD_ORG_ID` (`x-org-id`).

---

## Como Usar

### 1. Configuração Rápida

```bash
git clone https://github.com/nicolaszambel/jumpcloud-asset-toolkit.git
cd jumpcloud-asset-toolkit

cp .env.example .env
cp config.example.json config.json
```

Preencha sua `JUMPCLOUD_API_KEY` no arquivo `.env` e ajuste os prefixos/localização padrão em `config.json` conforme o padrão da sua empresa.

### 2. Testar sem Chave de API (`--dry-run`)

```bash
python import_assets.py --file examples/sample_batch.json --dry-run
```

### 3. Cadastrar / Atualizar Lote via API

```bash
python import_assets.py --file examples/sample_batch.json
```

---

## Fluxo com Foto de Etiquetas (IA + API)

Copie [`skills/register-labels/SKILL.md`](skills/register-labels/SKILL.md) para a pasta de skills do seu agente (Antigravity, Claude Code, Cursor, etc.). Depois, basta jogar a foto das caixas no chat para extrair os números de série/modelos e registrar tudo automaticamente via `import_assets.py`.

---

## Configuração do Servidor MCP (`mcp_server.py`)

Adicione ao `mcp_config.json` / `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "jumpcloud": {
      "command": "python",
      "args": ["C:/caminho/para/jumpcloud-asset-toolkit/mcp_server.py"],
      "env": {
        "JUMPCLOUD_API_KEY": "sua_api_key_aqui"
      }
    }
  }
}
```

---

## Licença

Distribuído sob a licença [MIT](LICENSE).
