# Catálogo de pontos de entrada por linguagem/framework

Use como fonte de padrões de busca. Sempre confirme abrindo o arquivo — heurística localiza,
leitura confirma.

## Java / Kotlin / Scala
- Spring: `@RestController`, `@Controller`, `@RequestMapping`, `@GetMapping`…`@DeleteMapping`,
  `@FeignClient`, `@KafkaListener`, `@RabbitListener`, `@JmsListener`, `@Scheduled`,
  `@EventListener`, `@PostConstruct`, `@SqsListener`
- Jakarta/JAX-RS: `@Path`, `@GET`, `@POST`, `@Provider`, `@WebServlet`, `@MessageDriven`
- Quarkus/Micronaut: `@Path`, `@Get`, `@Consumes`, `@Scheduled`, `@Incoming`/`@Outgoing` (SmallRye)
- Android: `Activity.onCreate`, `onClick`, `Service.onStartCommand`, `BroadcastReceiver.onReceive`, WorkManager
- CLI/batch: `public static void main`, Spring Batch `Job`/`Step`, Picocli `@Command`
- Busca: `grep -rn "@\(Rest\)\?Controller\|@RequestMapping\|@KafkaListener\|@Scheduled\|static void main"`

## Python
- FastAPI: `@app.get/post/...`, `APIRouter`, `Depends`, `@app.on_event`, lifespan
- Flask: `@app.route`, `@bp.route`, `add_url_rule`, `before_request`
- Django: `urls.py` (`path`, `re_path`), views/CBVs, `signals` (`post_save`), management commands
  (`BaseCommand.handle`), middleware, DRF `ViewSet`/`APIView`/`@action`
- Async/workers: Celery `@shared_task`/`@app.task`, RQ, APScheduler, `asyncio.run`, consumers aiokafka/pika
- CLI: `if __name__ == "__main__"`, `argparse`, `click`/`typer` (`@cli.command`)
- Lambda: `def handler(event, context)`

## JavaScript / TypeScript
- Express/Koa/Fastify: `app.get/post/use`, `router.<verb>`, `fastify.route`
- NestJS: `@Controller`, `@Get`, `@MessagePattern`, `@EventPattern`, `@Cron`, `@OnEvent`
- Next.js: `app/**/route.ts`, `page.tsx` (server components), `pages/api/**`, `getServerSideProps`,
  server actions (`"use server"`)
- React/Vue/Angular: `onClick`/`onSubmit`, `useEffect`, `dispatch`, `@Component` + `(click)`,
  services HTTP, roteadores (`react-router`, `vue-router`)
- Node: `process.argv`, `commander`, `worker_threads`, `bull`/`bullmq` `.process()`, `kafkajs` `eachMessage`
- Serverless: `exports.handler`, `functions/*.ts`

## C# / .NET
- ASP.NET Core: `[ApiController]`, `[HttpGet]`…, minimal APIs (`app.MapGet`), `Program.cs`/`Startup.cs`
- `BackgroundService.ExecuteAsync`, `IHostedService`, `[Function]` (Azure Functions), MassTransit `IConsumer<T>`
- WPF/WinForms: `*_Click`, `ICommand`, `OnStartup`

## Go
- `func main`, `http.HandleFunc`, `mux.HandleFunc`, gin `r.GET`, echo `e.POST`, chi `r.Route`
- gRPC: implementações de `*Server` gerados por protoc
- `go func`, `select` sobre canais, cron (`robfig/cron`), consumers sarama/confluent
- CLI: `cobra.Command{Run:}`, `flag.Parse`

## Ruby
- Rails: `config/routes.rb`, `ApplicationController` e filhos, `ActiveJob`/Sidekiq `perform`,
  callbacks de model (`after_create`), rake tasks
- Sinatra: `get '/path' do`

## PHP
- Laravel: `routes/web.php`, `routes/api.php`, Controllers, `Artisan::command`, Jobs, Listeners, Middleware
- Symfony: `#[Route]`, `Command`, Messenger handlers
- Legado: arquivos `.php` acessados diretamente, `$_GET`/`$_POST`

## C / C++
- `int main`, exports (`__declspec(dllexport)`, `extern "C"`), callbacks registrados,
  `signal()`, handlers de IPC/socket, entry points de driver/serviço

## Rust
- `fn main`, `#[tokio::main]`, axum `Router::route`, actix `#[get("/…")]`, rocket `#[post]`,
  `#[no_mangle] pub extern "C"`, `tokio::spawn`

## Swift / Objective-C
- `@main`, `AppDelegate`/`SceneDelegate`, `viewDidLoad`, `@IBAction`, SwiftUI `.onTapGesture`/`.task`,
  Vapor `app.get`

## SQL
- Stored procedures, funções, `TRIGGER` (`BEFORE/AFTER INSERT`), jobs de agendador (pgAgent, SQL Agent),
  views materializadas com refresh agendado

## Shell / Infra
- Scripts em `bin/`, `scripts/`, `entrypoint.sh`, `CMD`/`ENTRYPOINT` no Dockerfile,
  crontab, systemd units, GitHub Actions (`.github/workflows/*.yml`), Makefile targets

## Configuração que revela fronteiras
`application.yml`, `.env*`, `appsettings.json`, `settings.py`, `config/*.yaml`, `serverless.yml`,
`k8s/*.yaml` — mostram bancos, filas, caches e URLs de terceiros que virarão **atores**.
