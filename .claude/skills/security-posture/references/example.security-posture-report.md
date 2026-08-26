# Relatório de Postura de Segurança — acme-authd (binário distribuído)

*Gerado em 2026-08-26 · catálogo 0.1.0-seed · ASVS 5.0 · OWASP 2025 · códigos NÃO CONFERIDOS contra o texto oficial*

> Este relatório mapeia fraquezas e recomenda correções. Ele **não** contém prova de conceito armada nem instrução de exploração — a evidência é o suficiente para localizar e corrigir a falha.

---
## 1. Painel Executivo

| | |
|---|---|
| **Score de Segurança** | **10/100** (crítico) |
| **Criticidade do Alvo** | **Crítica** — ativo de sensibilidade crítica alcançável a partir de exposição internet |
| **Achados** | 6 — Crítica: 2 · Alta: 2 · Média: 2 |
| **Cadeia de suprimentos** | 1 dependências · 1 aviso(s) conhecido(s) |
| **Catálogo normativo** | 0.1.0-seed · ASVS 5.0 · OWASP 2025 |

### Em três frases

Daemon de autenticação distribuído como binário, que expõe login corporativo em TLS e mantém a base de credenciais local. Ele guarda o hash de senha de toda a força de trabalho e a chave que assina os tokens de sessão de todos os sistemas internos. Os dois maiores riscos são o armazenamento de senha em MD5 sem sal, que transforma um vazamento do arquivo de base em comprometimento imediato de todas as contas, e a ausência de qualquer limite de tentativas no endpoint de login exposto à internet.

<details><summary>Como o score foi calculado</summary>

Parte de 100 e desconta por achado: peso da severidade (crítica 25, alta 12, média 5, baixa 2) ajustado pela explorabilidade (fator 0,8 a 1,2). Sem curva, sem ponderação oculta.

- CRY-001 critical (25) × explorabilidade 4 (1.1) = −27.5
- AUTH-001 critical (25) × explorabilidade 5 (1.2) = −30.0
- ACC-001 high (12) × explorabilidade 3 (1.0) = −12.0
- SUP-001 high (12) × explorabilidade 3 (1.0) = −12.0
- CRY-002 medium (5) × explorabilidade 2 (0.9) = −4.5
- LOG-001 medium (5) × explorabilidade 1 (0.8) = −4.0

**10 = 100 − 90**

O score mede o que **foi avaliado**. Cobertura parcial está declarada na seção 6.

</details>

> **Atenção:** os códigos ASVS deste relatório vêm de um catálogo semente ainda não conferido contra o texto oficial publicado. Confirme antes de usar as referências em plano de correção formal.

---

## 2. Mapa da Superfície de Ataque

Caminho do dado não confiável até o ativo. **Vermelho** = controle quebrado ou ausente no caminho, confirmado por evidência.

```mermaid
flowchart LR
  subgraph ENTRADAS[Pontos de entrada]
    tcp_8443["TCP/8443 — POST /v1/login<br/><small>internet · SEM AUTENTICAÇÃO</small>"]
    unix_admin["Socket unix /var/run/authd.sock — comandos administrativos<br/><small>local · parcial</small>"]
    env_config["Variáveis de ambiente AUTHD_*<br/><small>local · SEM AUTENTICAÇÃO</small>"]
  end
  subgraph CONTROLES[Controles]
    tls_transporte{{"TLS no transporte<br/><small>fraco</small>"}}
    rate_limit{{"Limite de tentativas de login<br/><small>ausente</small>"}}
    hash_senha{{"Derivação de chave para senha<br/><small>quebrado</small>"}}
    authz_admin{{"Autorização dos comandos administrativos<br/><small>fraco</small>"}}
    trilha_auditoria{{"Trilha de eventos de autenticação<br/><small>ausente</small>"}}
  end
  subgraph ATIVOS[Ativos críticos]
    base_credenciais[("Base de credenciais (users.db)<br/><small>credentials · critical</small>")]
    chave_assinatura[("Chave de assinatura de token<br/><small>credentials · critical</small>")]
    dados_pessoais[("Cadastro de colaboradores<br/><small>personal-data · high</small>")]
  end
  tcp_8443 --> tls_transporte
  tls_transporte --> dados_pessoais
  tcp_8443 -.->|quebrado| rate_limit
  rate_limit --> base_credenciais
  hash_senha --> base_credenciais
  unix_admin --> authz_admin
  authz_admin --> chave_assinatura
  trilha_auditoria --> base_credenciais
  classDef quebrado fill:#fee,stroke:#c00,stroke-width:2px,color:#900;
  classDef ativo fill:#eef,stroke:#446;
  class rate_limit,hash_senha,trilha_auditoria quebrado;
  class base_credenciais,chave_assinatura,dados_pessoais ativo;
  linkStyle 2 stroke:#c00,stroke-width:2px;
  linkStyle 3 stroke:#c00,stroke-width:2px;
  linkStyle 4 stroke:#c00,stroke-width:2px;
  linkStyle 7 stroke:#c00,stroke-width:2px;
```

**Controles comprometidos:**

- **Limite de tentativas de login** (ausente) — `decompiled/auth_login.c:91`. Nenhuma contagem por origem, por conta ou global no caminho de autenticação.
- **Derivação de chave para senha** (quebrado) — `decompiled/auth_login.c:57`. MD5 de passagem única, sem sal e sem fator de custo.
- **Trilha de eventos de autenticação** (ausente) — `decompiled/auth_login.c:104`. Falha de login não gera registro; não há como detectar força bruta em andamento.

---

## 3. Descobertas Técnicas Detalhadas

### A04:2025 — Falhas Criptográficas

#### `CRY-001` Senhas armazenadas em MD5 de passagem única, sem sal

**Severidade:** Crítica · **Explorabilidade:** 4/5 · **Impacto técnico:** 5/5 · **Confiança:** confirmed

**O que um atacante consegue fazer**

De posse de uma cópia do users.db — obtida por backup mal protegido, acesso ao host ou pelo próprio socket administrativo — recuperar em minutos a senha em texto claro de praticamente toda a força de trabalho usando tabelas prontas, e reutilizá-las nos demais sistemas corporativos onde as pessoas repetem senha.

**Evidência técnica**

- `decompiled/auth_login.c:57` (verify_password) · decompiled

  ```
  MD5((unsigned char *)pass, strlen(pass), digest);
  ```
- `decompiled/auth_login.c:58` (verify_password) · decompiled

  ```
  return memcmp(digest, stored, 16) == 0;
  ```

**Referência normativa**

- **ASVS V6.2.2** (L1) — Senhas são armazenadas com função de derivação de chave resistente (argon2, scrypt, bcrypt, PBKDF2).
- CWE-916, CWE-759

> Nenhuma chamada a crypt, bcrypt, argon2 ou PBKDF2 aparece na tabela de símbolos importados.

#### `CRY-002` TLS aceita protocolo e cifras depreciados

**Severidade:** Média · **Explorabilidade:** 2/5 · **Impacto técnico:** 3/5 · **Confiança:** probable

**O que um atacante consegue fazer**

Em posição de rede privilegiada, forçar a negociação para TLS 1.0 com RC4 e, com tráfego suficiente, recuperar material de sessão. Exige posicionamento que a maior parte dos atacantes não tem, o que reduz a urgência sem eliminar o risco.

**Evidência técnica**

- `decompiled/tls_init.c:64` (tls_setup) · decompiled

  ```
  SSL_CTX_set_options(ctx, SSL_OP_NO_SSLv3);
  ```
- `decompiled/tls_init.c:71` (tls_setup) · decompiled

  ```
  SSL_CTX_set_cipher_list(ctx, "ALL:!aNULL");
  ```

**Referência normativa**

- **ASVS V11.1.1** (L1) — Apenas algoritmos criptográficos aprovados e não depreciados são usados.
- **ASVS V12.1.1** (L1) — Todo tráfego usa TLS; canais em texto claro são rejeitados.
- CWE-327

> Apenas SSLv3 é desabilitado; TLS 1.0 e 1.1 permanecem aceitos, e a lista de cifras é permissiva.

### A07:2025 — Falhas de Autenticação

#### `AUTH-001` Endpoint de login exposto à internet sem qualquer limite de tentativas

**Severidade:** Crítica · **Explorabilidade:** 5/5 · **Impacto técnico:** 4/5 · **Confiança:** confirmed

**O que um atacante consegue fazer**

Executar força bruta ou preenchimento de credenciais vazadas contra a porta 8443 a partir da internet, sem bloqueio, sem atraso e sem deixar rastro, até obter acesso válido a contas corporativas.

**Evidência técnica**

- `decompiled/auth_login.c:91` (handle_login) · decompiled

  ```
  res = verify_password(user, pass);
  ```

**Caminho do dado**

1. *entrada* — Requisição anônima chega em TCP/8443 — `decompiled/net_listen.c:118`
1. *propaga* — Usuário e senha são extraídos do corpo sem contagem por origem — `decompiled/auth_login.c:88`
1. *SINK* — Verificação de senha executada diretamente — `decompiled/auth_login.c:91`

**Referência normativa**

- **ASVS V6.3.1** (L1) — Endpoints de autenticação e de recuperação têm proteção contra força bruta (rate limiting, bloqueio progressivo).
- CWE-307

### A01:2025 — Controle de Acesso Quebrado

#### `ACC-001` Socket administrativo com permissão 0666 concede comandos privilegiados a qualquer processo local

**Severidade:** Alta · **Explorabilidade:** 3/5 · **Impacto técnico:** 5/5 · **Confiança:** confirmed

**O que um atacante consegue fazer**

Com qualquer execução de código no host — inclusive de um serviço não privilegiado comprometido — emitir comandos administrativos ao daemon, incluindo a exportação da chave de assinatura de token, e a partir dela forjar sessão de qualquer usuário em qualquer sistema interno.

**Evidência técnica**

- `decompiled/admin_cmd.c:58` (admin_bind) · decompiled

  ```
  chmod("/var/run/authd.sock", 0666);
  ```
- `decompiled/admin_cmd.c:73` (admin_dispatch) · decompiled

  ```
  if (cmd == CMD_EXPORT_KEY) { write(fd, signing_key, 32); }
  ```

**Referência normativa**

- **ASVS V8.1.1** (L1) — Autorização é verificada no servidor a cada requisição, com negação por padrão.
- CWE-732

### A03:2025 — Falhas na Cadeia de Suprimentos

#### `SUP-001` OpenSSL vinculado estaticamente em versão com vulnerabilidade conhecida

**Severidade:** Alta · **Explorabilidade:** 3/5 · **Impacto técnico:** 4/5 · **Confiança:** probable

**O que um atacante consegue fazer**

Explorar falha conhecida da biblioteca criptográfica embutida sem que atualizar o sistema operacional resolva — por estar vinculada estaticamente, a correção depende de recompilar e redistribuir o binário.

**Evidência técnica**

- `strings/acme-authd.strings:2841` · strings

  ```
  OpenSSL 1.1.1f  31 Mar 2020
  ```

**Referência normativa**

- **ASVS V15.2.1** (L1) — Dependências de terceiros são inventariadas e verificadas contra vulnerabilidades conhecidas.
- CWE-1104

> Versão identificada por string embutida, não por manifesto: a confiança é 'provável', não 'confirmada'. Confirmar com o fornecedor do binário.

### A09:2025 — Falhas de Registro e Alerta

#### `LOG-001` Falha de autenticação não gera registro algum

**Severidade:** Média · **Explorabilidade:** 1/5 · **Impacto técnico:** 2/5 · **Confiança:** confirmed

**O que um atacante consegue fazer**

Não é explorável por si só, mas garante que a força de bruta descrita em AUTH-001 aconteça sem deixar rastro: não há evento para alertar, nem dado para investigar depois do incidente.

**Evidência técnica**

- `decompiled/auth_login.c:104` (handle_login) · decompiled

  ```
  return AUTH_FAIL;
  ```

**Referência normativa**

- **ASVS V16.1.1** (L1) — Eventos de segurança (login, falha de autorização, mudança de permissão) são registrados com identificação e horário.
- CWE-778

> Nenhuma chamada a syslog, openlog ou escrita em arquivo aparece no caminho de falha.

### A03:2025 — Falhas na Cadeia de Suprimentos — dependências

Base consultada: semente local de 2026-08-26 (identificação por string embutida, não por manifesto). 1 dependências inventariadas em 1 manifesto(s).

| Severidade | Pacote | Versão | Aviso | Corrigido em |
|---|---|---|---|---|
| Crítica | `openssl` | 1.1.1f | CVE-2021-3711 | 1.1.1l |

> Ausência de aviso não é ausência de risco: a base local é semente, não feed mantido.

---

## 4. Matriz de Decisão

Ordenada por **Explorabilidade × Impacto Técnico**. O topo é o que se corrige primeiro.

| # | Falha | Explorabilidade | Impacto Técnico | Produto | Impacto no Negócio | Severidade |
|---|---|:---:|:---:|:---:|---|---|
| 1 | `CRY-001` Senhas armazenadas em MD5 de passagem única, sem sal | 4 | 5 | **20** | Alto | Crítica |
| 2 | `AUTH-001` Endpoint de login exposto à internet sem qualquer limite de tentativas | 5 | 4 | **20** | Alto | Crítica |
| 3 | `ACC-001` Socket administrativo com permissão 0666 concede comandos privilegiados a qualquer processo local | 3 | 5 | **15** | Alto | Alta |
| 4 | `SUP-001` OpenSSL vinculado estaticamente em versão com vulnerabilidade conhecida | 3 | 4 | **12** | Alto | Alta |
| 5 | `CRY-002` TLS aceita protocolo e cifras depreciados | 2 | 3 | **6** | Medio | Média |
| 6 | `LOG-001` Falha de autenticação não gera registro algum | 1 | 2 | **2** | Medio | Média |

Explorabilidade: 1 = exige acesso privilegiado e condições raras; 5 = anônimo, remoto, com ferramenta pronta. Impacto técnico: 1 = informação marginal; 5 = execução de código ou comprometimento do ativo.

---

## 5. Recomendações Estratégicas

### REC-001 — Correção Direta no Código · trata `CRY-001`, `AUTH-001`

- **Ação:** Substituir MD5 por Argon2id na verificação de senha, com migração transparente: no próximo login bem-sucedido, re-derivar o hash e regravar. Simultaneamente, introduzir contagem de tentativas por conta e por origem no caminho de autenticação.
- **Efetividade:** Alta
- **Esforço:** Alto (5 a 8 dias de desenvolvimento, mais regressão do fluxo de login e janela de migração)
- **Trade-off:** Elimina a causa raiz de CRY-001 e AUTH-001 de forma permanente, mas exige recompilar e redistribuir o binário a todos os hosts, e a migração transparente convive com hashes MD5 até que cada usuário faça login — quem não entrar continua vulnerável. Atrasa a próxima entrega de funcionalidade em pelo menos uma sprint.

### REC-002 — Mitigação via Perímetro · trata `AUTH-001`, `CRY-002`

- **Ação:** Colocar o daemon atrás de um proxy reverso que termine TLS com política moderna e aplique limite de tentativas por origem e por conta, bloqueando a porta 8443 no firewall para acesso direto.
- **Efetividade:** Media
- **Esforço:** Baixo (algumas horas de configuração)
- **Trade-off:** Corta a exploração externa de AUTH-001 e CRY-002 hoje, sem tocar no binário, e é o único caminho viável enquanto REC-001 não fica pronto. Porém não remove nenhuma falha: a base continua em MD5, e quem já estiver dentro da rede contorna o proxy. Acrescenta um ponto de falha e custo operacional contínuo, e o limite por origem gera falso positivo em usuários atrás de NAT corporativo.

### REC-003 — Observabilidade e Detecção · trata `LOG-001`, `AUTH-001`

- **Ação:** Instrumentar o proxy reverso para emitir evento por falha de autenticação com origem, conta e horário, encaminhar ao SIEM e alertar em limiar de tentativas por janela.
- **Efetividade:** Baixa
- **Esforço:** Medio (2 a 3 dias, incluindo integração e calibragem do alerta)
- **Trade-off:** Não impede ataque nenhum, mas é o que transforma LOG-001 de ponto cego em detecção: hoje uma força bruta em andamento é invisível. Em compensação, o registro passa a conter nome de conta e endereço de origem, o que é dado pessoal e cria obrigação de retenção e proteção — mal gerido, o próprio log vira alvo.

### REC-004 — Mudança de Processo · trata `SUP-001`

- **Ação:** Exigir do fornecedor do binário a lista de materiais de software (SBOM) e um compromisso de prazo para recompilação quando surgir vulnerabilidade em dependência estática.
- **Efetividade:** Media
- **Esforço:** Baixo (negociação contratual, sem custo de engenharia)
- **Trade-off:** Resolve a cegueira estrutural de SUP-001 — hoje a versão do OpenSSL só é conhecida por string embutida, e a confiança do achado é 'provável' por isso. Não corrige nada por si só, e depende de contrapartida do fornecedor, que pode não existir se o contrato já estiver assinado.

---

## 6. Escopo e Limitações

- **Alvo:** binary · exposição internet
- **Método:** decompilation, disassembly, strings
- **Analisado em:** 2026-08-26
- **Arquivos examinados:** 7

**Limitações:**

- Binário stripped: os nomes de função vêm da reconstrução do Ghidra, não da tabela de símbolos original.
- Análise exclusivamente estática — o daemon não foi executado.
- A versão do OpenSSL foi lida de string embutida e não pôde ser confirmada por manifesto.

**Não avaliado nesta rodada:**

- Protocolo do socket administrativo além dos dois comandos identificados.
- Rotinas de replicação da base entre instâncias.
- Configuração de implantação (systemd, permissões de arquivo em produção).

Cobertura parcial não é cobertura total: o score reflete apenas o que foi examinado.
