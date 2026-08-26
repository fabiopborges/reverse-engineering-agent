# Rastreamento de dado não confiável

Protocolo para seguir dado de origem externa até uma função perigosa. Não há motor de taint
automático aqui: o rastreamento é leitura dirigida, e a evidência de cada passo é o que o
substitui.

## O atalho que economiza a maior parte do trabalho

Se `docs/<slug>/sequence/specs/*.spec.json` existe, **o caminho já está mapeado**. Um spec de
fluxo é literalmente fonte → propagação → sink:

- `entrypoint` = a fonte (rota HTTP, comando, consumidor de fila)
- `messages` com `type: synchronous` para ator `database`/`queue`/`thirdparty` = os sinks
- `fragment` do tipo `alt` com condição de validação = o sanitizador (ou a falta dele)

Leia os specs antes de abrir código. Cada `source.excerpt` já traz a linha exata, verificada.

## Fontes (onde entra dado não confiável)

| Categoria | Sinais |
|---|---|
| HTTP | corpo, query string, cabeçalho, cookie, caminho, `multipart` |
| Rede | socket, gRPC, mensagem de fila, webhook |
| Processo | `argv`, `stdin`, variável de ambiente, arquivo de configuração editável |
| Armazenamento | arquivo enviado, campo de banco alimentado por usuário (**taint de segunda ordem**) |
| Terceiros | resposta de API externa, conteúdo de pacote, resultado de LLM |

Duas fontes esquecidas com frequência: **dado que já está no banco** porque um usuário o gravou
antes, e **resposta de serviço externo** tratada como confiável por ser "interna".

## Sinks (onde o dado causa dano)

| Sink | Linguagens · sinais |
|---|---|
| SQL | concatenação em `execute`, `raw`, `query`, f-string com `SELECT`, `$where` |
| Comando | `system`, `exec*`, `popen`, `subprocess(..., shell=True)`, `Runtime.exec`, `child_process.exec` |
| Código | `eval`, `Function()`, `pickle.loads`, `yaml.load`, `ObjectInputStream`, `unserialize` |
| Caminho | `open`, `readFile`, `sendFile`, `path.join` com entrada — travessia de diretório |
| HTML | `innerHTML`, `dangerouslySetInnerHTML`, template sem escape, `v-html` |
| Requisição | cliente HTTP com URL derivada de entrada — SSRF |
| Cripto | chave, IV, sal ou semente derivados de entrada; comparação de segredo com `==` |
| Redirecionamento | `Location` montado com entrada |
| Log | entrada não sanitizada em log — injeção de log e envenenamento de trilha |

## Sanitizadores que contam (e os que não contam)

Conta: consulta parametrizada, allowlist de valores, validação de schema com tipo e formato,
codificação no contexto de saída, `subprocess` com lista de argumentos.

**Não conta**, e é onde a maioria dos falsos negativos nasce:

- escapar aspas à mão antes de concatenar SQL;
- validar no cliente (o servidor recebe o que o atacante quiser);
- checar extensão de arquivo pelo nome;
- `str()` ou cast de tipo tratado como sanitização;
- allowlist aplicada em um caminho e ausente no outro que chega ao mesmo sink.

## Protocolo

1. Liste as fontes do alvo (ou leia os `entrypoint` dos specs de fluxo).
2. Para cada fonte, siga a variável: atribuição, parâmetro, campo de objeto, chave de dicionário.
3. Pare quando chegar a um sink, a um sanitizador que de fato neutraliza, ou à borda do
   repositório — nesse último caso registre em `notAssessed`.
4. Anote `file`, `line` e `excerpt` **em cada passo**, não só no sink. O caminho é o achado; só o
   sink é anedota.
5. Se o caminho depende de configuração (flag, variável de ambiente, modo de depuração), diga
   qual e rebaixe a `confidence` para `probable`.

## Padrões que valem procurar direto

Antes de rastrear tudo, três varreduras rendem muito:

```bash
rg -n "shell=True|os\.system|eval\(|pickle\.loads|yaml\.load\(" --type py
rg -n "innerHTML|dangerouslySetInnerHTML|v-html" --type ts --type js
rg -n "md5|sha1|DES|RC4|ECB|Math\.random|random\.random" -i
rg -n "verify=False|InsecureSkipVerify|rejectUnauthorized:\s*false|NODE_TLS_REJECT"
rg -n "DEBUG\s*=\s*True|ALLOW_ALL_ORIGINS|Access-Control-Allow-Origin.*\*"
```

Cada acerto ainda precisa de leitura: `md5` num checksum de arquivo não é falha; `md5` em senha é.
O sinal localiza, a leitura confirma — mesma disciplina do mapeamento de fluxo.
