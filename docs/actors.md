# Actor interface of keri without hio (draft 3)

Base: keripy main `6cef2311`. Python 3.14, Pykka 4.5.0, Falcon 4.4.0. Everything
not listed here keeps the shape it has upstream.

## Rules

- `keri.acting.Actor` is a `pykka.ThreadingActor`. Start: `ref = Klas.start(...)`,
  `proxy = ref.proxy()`. `proxy.method(...)` returns a future (`.get()`),
  `proxy.method.defer(...)` sends without a future.
- An actor object can be built without starting it: `x = Signaler(); x.push(...)`.
  Its methods are ordinary methods. Children and timers only start with `.start()`
  (hook `.opened()`, counterpart `.closed()`). Do not override `on_start`/`on_stop`.
- One writer. All LMDB writes run in one actor, `ScribeActor`. A Habery reaches it by
  its own handle, `keri.acting.Scribe`, made with the first Actor that is given that
  database (`Actor(db=hby.db)`). Haberies of one process share the actor, so steps that
  touch the databases of two of them can not wait on each other forever.
  With no actors there is no Scribe, writes run in the caller, so synchronous tests
  are unaffected. `hby.db.scribe` is the Scribe or `None`; `hby.ks`, `Reger`, `Noter`
  and the witness `Mailboxer` share it by `.master = hby.db`.
- `@owned` methods (process*, makeHab, rotate, parse, ...) can be called from any
  thread. They run as one indivisible step of the Scribe.
- `hby.close()` (or `db.close()`) stops every actor of that Habery, then its Scribe,
  then closes the files. That is the group stop. `keri.acting.halt(ref_or_proxy, ...)`
  stops single actors and interrupts what they wait on, as does `ref.stop()`.
  `ref.finish()` stops an actor after the messages it was already sent.
- Waiting: `keri.acting.wait(future, timeout=None)`; `hby.until(test, timeout=None)`
  waits, without polling, until `test()` is truthy and returns the value. `test` runs
  in the Scribe after each change; it must not call a proxy.
- An exception that ends an actor makes all `until` waits of that Habery raise it.
- No injected time. No `tymth`, `tock`, `Doist`. Periodic work is a plain method such
  as `processEscrows()` which a test can call directly on an unstarted actor.

## Cues

`Kevery`, `Tevery`, `Revery`, `Exchanger`, `Verifier`, `Regery` keep `.cues`, now a
`keri.help.Cues`, a subclass of `Deck`. Without a subscriber it holds cues exactly as
before (`popleft`, `pull`, `len`). `cues.subscribe(proxy.method)` sends each cue to an
actor instead. All cue, msgs, evts, reps, gets and sent decks between actors are gone.

## Parser

`parse`, `parseOne`, `parseOneBare`, `extract` unchanged. `parsator` is replaced by
`parser.feed(data, local=)`: appends to `.ims`, processes each complete message, keeps
the incomplete rest, returns True when nothing is left. `allParsator`, `onceParsator`
are gone (use `parse`, `parseOne`). `groupParsator` is `extractGroup`, `msgParsator` is
`extractMsg`; both plain methods that return their result, and raise
`keri.core.parsing.StreamPause` if unframed and incomplete.

## hio utilities now in keri.help

`Deck`, `Cues`, `Hict`, `Mict`, `ogler`, `ogling`, `filing` (`Filer`, `openFiler`).

## Replacements

| upstream | now |
|---|---|
| `HaberyDoer`, `BaserDoer`, `KeeperDoer`, `ManagerDoer`, `ConfigerDoer` | gone; `with openHby()` / `hby.close()` etc. |
| `Receiptor.msgs.append(dict(pre,sn,auths))`, `yield from .receipt()` | `Receiptor.receipt(pre, sn, auths, done=None)`; also `.get(pre, sn)`, `.catchup(pre, wit)` |
| `WitnessReceiptor.msgs/.cues` | `.receipt(pre, sn=None)` returns when fully receipted |
| `WitnessInquisitor.msgs/.sent` | `.query(...)`, `.telquery(...)` return the Responses |
| `WitnessPublisher.msgs/.cues` | `.publish(pre, msg, done=None, said=None)` |
| `HTTPMessenger`, `TCPMessenger` `.msgs/.sent/.idle` | `.send(msg)`, future is done when `idle` was |
| `HTTPStreamMessenger`, `TCPStreamMessenger` | `.deliver()` |
| `Poster.evts/.cues`, `.sent()` | `.send(dest, topic, serder, ...)` returns True once delivered, `.sendEventToDelegator(sender, hab, fn)` |
| `StreamPoster` | Actor. `.send(serder, attachment)` adds, `.deliver()` sends and returns one result per recipient: `Response` over HTTP, the stream over TCP |
| `Anchorer.delegation/.complete` | same names; test for waits: `keri.app.delegating.delegated(hby, prefixer, number, diger=None)` |
| `Counselor.start(...)` | `Counselor.counsel(ghab, prefixer, number, diger)` (`start` is a Pykka name); test for waits: `keri.app.grouping.counseled(hby, prefixer, number, diger=None)` |
| `Registrar.complete`, `Credentialer.complete` | same names; for waits `keri.vdr.credentialing.registered(rgy, pre, sn=0)`, `credentialed(rgy, said)` |
| `RegeryDoer(rgy)` | `keri.acting.Sweeper.start(rgy, db=hby.db)`; calls `processEscrows` of each argument twice a second |
| `Oobiery.doers`, `Authenticator.doers` | both are Actors |
| `Registrar.witDoer`, `Anchorer.witDoer` | `Registrar.witPub`, `Anchorer.publisher`: proxies of a `WitnessPublisher`, started at first use |
| `Pruner` of KRAM | Actor `Pruner(kramer, tock=1.0)`, `.prune()` |
| `end.ending.setup()` returning doers | starts the server and returns the Habery; `.close()` stops it |
| `Consoler` doer | Actor, `.service()` handles one line |
| `Clienter` | plain object; `.request(method, url, body, headers, notify)` returns an `Inquiry` with `.responses` |
| `httpClient(hab, wit)` returning (client, doer) | returns a proxy of `keri.app.clienting.HttpClient`; `.request(method, path, headers, body)` future of `Response(version, status, reason, headers, body)`, whose `.data` is the JSON body or None |
| form request bodies | `keri.app.clienting.formData(fields)` returns `(contentType, body)` |
| mailbox events outside of `Poller` | `keri.app.indirecting.mailboxSource(hab, witness, msg, timeout)` returns an `EventSource` |
| `streamCESRRequests` returning a count | returns the list of futures |
| `MailboxDirector`, `Poller` | Actors. `MailboxDirector.received(msg)`, `.addPoller(hab, witness)` |
| `QueryDoer` | gone; `KeyStateNoticer`, `LogQuerier`, `SeqNoQuerier`, `AnchorQuerier` have `.query()` that returns when the state is reached |
| `Respondant.reps/.cues` | `.reply(src, dest, rep, topic)`, `.cue(cue)` |
| `WitnessStart` | `Witness`; `.received(msg)`, `.cue(cue)` |
| `setupWitness(...)` returning doers | starts and returns a list of ActorRefs |
| `createHttpServer(...)` | starts and returns ActorRef of `keri.app.serving.HttpServer`; port bound on return, OSError if taken |
| `Signaler.expireDo` | `.expire()` |
| hio `tcp.Client`, `tcp.Server` | `keri.app.clienting.TcpClient`, `keri.app.serving.TcpServer` |
| `Director(hab, client)` | Actor, `.direct()` does what `do` did |
| `Reactor(hab, client)` | Actor, `.received(data)`, `.cue(cue)` |
| `Directant(hab, port=)`, `Reactant(hab, wire)` | Actors; one Reactant per connection |
| `runController(doers, expire)` | `keri.app.directing.runController(hby_or_hbys, expire=0.0)`: waits until an actor fails, expire seconds pass or Ctrl-C |
| kli `handler(args)` returning doers | does the work and returns `None`. Errors propagate to `kli.main` |
| kli `XDoer(...)` classes | plain functions or, where a command keeps state, a plain class such as `Joiner` |

## Writing a command

A command runs in the main thread. It starts the actors it needs and waits for them.

    with closing(setupHby(name=name, base=base, bran=bran)) as hby:
        MailboxDirector.start(hby=hby, topics=["/receipt"])
        poster = Poster.start(hby=hby).proxy()
        hab = hby.habByName(alias)
        ...
        delivered(poster.send(src=hab.pre, dest=recp, topic="multisig", serder=exn, attachment=atc))
        hby.until(lambda: hby.db.cgms.get(keys=(pre, number.qb64)))

`keri.cli.common` has `closing`, `delivered`, `flush`, `propose`, `contactPrefix` and `witnessCodes`.
Because other actors keep working between two statements, whatever must happen together goes in one
`@owned` method or one `scribe.perform(...)`.

## Differences from keripy that show

* `WitnessReceiptor` pairs each receipt with a witness by the index in the receipt. keripy pairs them
  in order of arrival, which can store a receipt under the wrong witness.
* A registry event that waits for its anchor stays in escrow when a processor of nonlocal events sees
  it first. keripy drops it, which its cooperative scheduling usually hides.
* A command that sends to a recipient without a usable endpoint ends with an error. In keripy some of
  them wait forever.
* `MailboxDirector` polls a witness that is also the mailbox once. keripy polls it twice, so each message
  can be processed twice, and a member can get the same group proposal two times.
* `kli watcher adjudicate` works. In keripy its class hides the one it means to use.
