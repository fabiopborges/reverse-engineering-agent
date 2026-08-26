# Catálogo ASVS 5.0 (níveis 1 e 2) × OWASP Top 10 2025

*Gerado de `data/asvs-catalog.json` — versão 0.1.0-seed. Não edite este arquivo: edite o JSON.*

> **Os códigos ainda não foram conferidos contra o texto oficial publicado.** Eles vieram de
> semente e servem para estruturar a avaliação; antes de citar num plano de correção formal,
> confira em owasp.org/ASVS e atualize `idsVerified` no JSON.

## Categorias OWASP

| Código | Categoria |
|---|---|
| `A01:2025` | Controle de Acesso Quebrado (Broken Access Control) |
| `A02:2025` | Configuração Insegura (Security Misconfiguration) |
| `A03:2025` | Falhas na Cadeia de Suprimentos (Software Supply Chain Failures) |
| `A04:2025` | Falhas Criptográficas (Cryptographic Failures) |
| `A05:2025` | Injeção (Injection) |
| `A06:2025` | Design Inseguro (Insecure Design) |
| `A07:2025` | Falhas de Autenticação (Authentication Failures) |
| `A08:2025` | Falhas de Integridade (Software or Data Integrity Failures) |
| `A09:2025` | Falhas de Registro e Alerta (Logging & Alerting Failures) |
| `A10:2025` | Tratamento Inadequado de Exceções (Mishandling of Exceptional Conditions) |

## Requisitos

### V1 — Encoding and Sanitization

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V1.2.1** | L1 | A05:2025 | Consultas a banco usam parametrização ou API que separa código de dado; nunca concatenação de string. | `f-string em SQL`, `concatenação com input`, `raw query com interpolação` |
| **V1.3.1** | L1 | A05:2025 | Comandos de sistema operacional não são montados com dado não confiável; usa-se API com argumentos separados. | `shell=True com input`, `os.system`, `exec com concatenação` |
| **V1.4.1** | L1 | A05:2025 | Saída para HTML é codificada conforme o contexto de renderização. | `dangerouslySetInnerHTML`, `innerHTML com dado externo`, `template sem escape` |

### V11 — Cryptography

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V11.1.1** | L1 | A04:2025 | Apenas algoritmos criptográficos aprovados e não depreciados são usados. | `DES`, `RC4`, `MD5`, `SHA1`, `ECB` |
| **V11.2.1** | L1 | A04:2025 | Valores com significado de segurança usam gerador criptograficamente seguro. | `random.random`, `Math.random para token`, `rand() para senha` |
| **V11.3.1** | L2 | A04:2025 | Chaves e segredos não são embutidos no código nem versionados. | `chave em constante`, `senha em settings`, `token em repositório` |

### V12 — Secure Communication

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V12.1.1** | L1 | A04:2025 | Todo tráfego usa TLS; canais em texto claro são rejeitados. | `http:// em produção`, `verify=False`, `TLS desativado` |

### V13 — Configuration

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V13.1.1** | L1 | A02:2025 | Modo de depuração e páginas de erro detalhadas estão desativados em produção. | `DEBUG=True`, `stack trace exposto`, `console habilitado` |
| **V13.2.1** | L1 | A02:2025 | Credenciais padrão e contas de exemplo não existem no ambiente implantado. | `senha admin/admin`, `seed de demonstração em produção` |
| **V13.3.1** | L2 | A02:2025 | CORS restringe origens explicitamente; curinga não é usado com credenciais. | `ALLOW_ALL_ORIGINS`, `Access-Control-Allow-Origin: *` |

### V14 — Data Protection

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V14.1.1** | L1 | A04:2025 | Dado pessoal só é enviado a terceiro com base legal, e o envio é registrado. | `dado identificável para API externa`, `ausência de consentimento`, `sem registro do envio` |
| **V14.2.1** | L1 | A04:2025 | Dado sensível não é gravado em log nem em mensagem de erro. | `log de senha`, `token em traceback`, `PII em log` |
| **V14.3.1** | L2 | A01:2025 | Arquivo gerado sob demanda só é acessível a quem o solicitou, e expira. | `export sem verificação de dono`, `arquivo em diretório público` |

### V15 — Secure Coding and Architecture

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V15.2.1** | L1 | A03:2025 | Dependências de terceiros são inventariadas e verificadas contra vulnerabilidades conhecidas. | `dependência sem versão travada`, `CVE conhecida não corrigida` |
| **V15.2.2** | L2 | A08:2025 | Artefatos de terceiro têm integridade verificada (lockfile com hash, assinatura). | `download em runtime`, `npx -y de pacote remoto`, `curl | sh` |
| **V15.3.1** | L2 | A06:2025 | Operações que alteram estado crítico são atômicas ou têm compensação definida. | `escrita em massa sem transação`, `efeito parcial não tratado` |

### V16 — Security Logging and Error Handling

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V16.1.1** | L1 | A09:2025 | Eventos de segurança (login, falha de autorização, mudança de permissão) são registrados com identificação e horário. | `ausência de trilha`, `auditoria opcional`, `falha de gravação silenciosa` |
| **V16.2.1** | L2 | A10:2025 | Exceções são tratadas de forma que a falha não deixe o sistema em estado inconsistente nem passe despercebida. | `except genérico que engole`, `erro só logado em caminho crítico`, `falha silenciosa` |

### V2 — Validation and Business Logic

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V2.1.1** | L1 | A05:2025 | Entrada de fonte não confiável é validada por allowlist de tipo, tamanho e formato antes do uso. | `ausência de validação de schema`, `parsing direto de request`, `cast sem verificação` |
| **V2.3.1** | L2 | A06:2025 | Regras de negócio críticas são aplicadas no servidor, não apenas no cliente. | `validação só no frontend`, `preço/permissão vindo do request` |

### V6 — Authentication

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V6.2.1** | L1 | A07:2025 | Senhas têm no mínimo 12 caracteres e são verificadas contra lista de senhas comprometidas. | `mínimo menor que 12`, `validadores de senha desativados` |
| **V6.2.2** | L1 | A04:2025 | Senhas são armazenadas com função de derivação de chave resistente (argon2, scrypt, bcrypt, PBKDF2). | `md5`, `sha1`, `sha256 sem KDF`, `hash sem salt` |
| **V6.3.1** | L1 | A07:2025 | Endpoints de autenticação e de recuperação têm proteção contra força bruta (rate limiting, bloqueio progressivo). | `ausência de throttle`, `endpoint público sem limite`, `reset de senha sem limite` |
| **V6.4.1** | L2 | A07:2025 | Fluxo de recuperação de senha usa token de uso único, com validade curta, e não revela existência de conta. | `token sem expiração`, `mensagem que diferencia conta existente` |

### V7 — Session Management

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V7.1.1** | L1 | A07:2025 | Identificador de sessão é regerado na autenticação e invalidado no logout. | `logout só no cliente`, `sessão não rotacionada` |
| **V7.2.1** | L1 | A07:2025 | Sessões expiram por inatividade e têm prazo absoluto. | `token sem exp`, `refresh eterno` |
| **V7.3.1** | L1 | A04:2025 | Tokens de sessão são guardados em local que não é acessível a script no navegador (cookie httpOnly). | `localStorage com token`, `sessionStorage com JWT` |

### V8 — Authorization

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V8.1.1** | L1 | A01:2025 | Autorização é verificada no servidor a cada requisição, com negação por padrão. | `permissão só na UI`, `endpoint sem permission_class`, `default permissivo` |
| **V8.1.2** | L1 | A01:2025 | Acesso a objeto por identificador verifica se o solicitante é titular do recurso. | `get por id sem filtro de dono`, `IDOR` |
| **V8.2.1** | L2 | A01:2025 | Mudança de permissão de um usuário tem efeito imediato e é registrada em trilha de auditoria. | `sincronização assíncrona de permissão`, `falha silenciosa em sync` |

### V9 — Self-contained Tokens

| Requisito | Nível | OWASP | Exigência | Sinais de violação |
|---|:---:|---|---|---|
| **V9.1.1** | L2 | A04:2025 | Tokens autocontidos têm assinatura verificada, algoritmo fixado e expiração validada. | `alg none aceito`, `verify=False`, `assinatura não checada` |
