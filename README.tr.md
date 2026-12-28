# Advanced Web Search

**[English](README.md) · 🌐 Türkçe**

Bir soru sorun. Uygulama akademik dizinlerde ve web'de arar, bulduklarını puanlar, numaralı atıfları olan
bir rapor yazar ve ardından atıflı iddiaları kaynakların metniyle karşılaştırır.

Kendi bilgisayarınızda çalışır ve tarayıcıda açılır. Dil modeli olarak zaten kullandığınız Claude Code,
Codex veya OpenCode'u, Ollama ile yerel bir modeli, kendi sunucunuzu ya da API anahtarıyla bir bulut
sağlayıcısını seçebilirsiniz. Uygulamada hesap açılmaz, kullanım verisi toplanmaz.

![Tamamlanmış bir rapor: kaynaklar, atıf kontrolünün sonucu ve ikinci görüş](assets/screenshots/tr/report.png)

*Bütün görsellerde uydurma örnek veriler var. İçlerindeki çalışmalar, yerler ve kullanım limitleri gerçek değildir.*

- [Ne yapar, ne yapmaz](#ne-yapar-ne-yapmaz)
- [Kurulum ve başlatma](#kurulum-ve-başlatma)
- [Claude, Codex veya OpenCode aboneliğinizi kullanın](#claude-codex-veya-opencode-aboneliğinizi-kullanın)
- [Diğer modeller](#diğer-modeller)
- [Özellikler](#özellikler)
- [Kendi ajanınızdan kullanın (MCP)](#kendi-ajanınızdan-kullanın-mcp)
- [Ayarlar ve veri klasörü](#ayarlar-ve-veri-klasörü)
- [Güvenlik ve gizlilik](#güvenlik-ve-gizlilik)
- [Docker](#docker)
- [Lisanslar](#lisanslar)
- [Geliştirme](#geliştirme)

## Ne yapar, ne yapmaz

1. **Planlar.** Model, sorunuzu alt sorulara böler. Arama başlamadan önce planı düzenleyebilirsiniz.
2. **Arar.** OpenAlex, Crossref, arXiv, Europe PMC, Semantic Scholar, DOAJ, PubMed ve web'de arar; hiçbiri
   için anahtar gerekmez. Bulabildiği açık erişimli tam metinleri okur.
3. **Puanlar.** İlgi, otorite, güncellik, atıf etkisi ve kanıt türüne bakar. Bir kaynağın neden tutulduğunu veya
   elendiğini görebilir, ağırlıkları değiştirebilirsiniz.
4. **Yazar.** Raporu, tutulan kaynaklardan alınan bölümlere dayanarak yazar.
5. **Kontrol eder.** Bir model, atıflı iddiaları kaynak metniyle karşılaştırır ve her birini *destekliyor*,
   *kısmen destekliyor*, *desteklemiyor* veya *kontrol edilemedi* diye işaretler. Çok sayıda iddia tutmazsa rapor
   bir kez yeniden yazılır.

Şu sınırları aklınızda tutun:

- **Yalnızca atıflı iddialar kontrol edilir.** Atıfı olmayan cümleler kontrol edilmez. Bir araştırmadaki kontrol sayısı da
  sınırlıdır: *Hızlı* derinlikte 20, *Standart*ta 30, *Derin*de 40, *Kapsamlı*da 60.
- **Kontrol yanılabilir.** Bunu bir dil modeli yapar ve kaynağı yanlış okuyabilir. Kalite puanı uygulamanın kendi
  ölçümüdür, raporun doğru olduğunu kanıtlamaz.
- **Atıfın rengi kaynağa aittir.** Aynı kaynağa birkaç kez atıf yapıldıysa bütün işaretler o kaynağın en sorunlu
  sonucunu gösterir. Üstteki "iddia destekli" sayısına kısmen desteklenenler de dahildir.
- **Ücretli makalelerin çoğunda yalnızca özet okunur.**
- **Kaynağın puanı, soruya ne kadar uygun olduğunu gösterir**, doğru olup olmadığını değil.

Önemli bir karar için kaynakların kendisini okuyun.

## Kurulum ve başlatma

PyPI paketi henüz yok, bu yüzden bu deponun bir kopyasından kurulur. Konteyner kullanmak isterseniz
[Docker](#docker) bölümüne bakın.

Gerekenler:

- **Python 3.11–3.14.** [uv](https://docs.astral.sh/uv/) kuruluysa gerektiğinde Python'ı kendisi indirir.
- **Node.js 20 veya üstü.** Kurulum sırasında web sayfasını derlemek için.
- Metinleri arayıp sıralayan iki yerel model için **yaklaşık 3,4 GB** boş yer, ayrıca kurulan paketler için yer.

**macOS ve Linux**

```bash
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search
./setup.sh
./start.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Uygulama <http://127.0.0.1:8787> adresinde açılır. Durdurmak için terminalde Ctrl+C'ye basın. Seçenekler
başlatma betiğine yazılır, örneğin `./start.sh --port 9000 --no-browser`.

`./setup.sh --yes` soru sormadan kurar. conda gibi diğer seçenekleri `./setup.sh --help` listeler. Windows'ta bunların
adı `-Yes`, `-Method`, `-Models` biçimindedir.

**İlk araştırma daha uzun sürer**, çünkü iki yerel model Hugging Face'ten indirilir. Bunu önceden yapmak için
`./setup.sh --models` (Windows'ta `-Models`) çalıştırın. Modeller olmadan da uygulama çalışır, ama kaynakları
ortak kelimelere göre arar ve sıralar; bu daha az isabetlidir. Böyle olduğunda bir uyarı gösterilir.

**Güncellemek için** `git pull` çalıştırın, sonra kurulumu ve başlatmayı tekrarlayın. Kurulum yalnızca eskiyen
bölümleri yeniler.

## Claude, Codex veya OpenCode aboneliğinizi kullanın

Bu programlardan biri aynı bilgisayarda kuruluysa ve oturum açtıysanız uygulama onu sizin hesabınızla çalıştırabilir.
API anahtarı girmezsiniz.

| Program | Kurulum | Oturum açma | Sürüm |
| --- | --- | --- | --- |
| Claude Code | `npm install -g @anthropic-ai/claude-code` | `claude auth login` | 2.1.358 ile geliştirildi |
| Codex | `npm install -g @openai/codex` | `codex login` | 0.179.0 veya üstü |
| OpenCode | `npm install -g opencode-ai` | `opencode auth login` | 1.19.6 ve 2.6.7 ile geliştirildi |

1. Programı kurun ve terminalde oturum açın.
2. Ana sayfada ya da *Ayarlar → Sağlayıcılar* bölümünde programı seçin. Uygulama bu programları kendiliğinden
   seçmez.
3. İsterseniz *Ayarlar → Roller* bölümünde planlama, yazım ve kontrol için ayrı modeller seçin. Claude Code ve Codex için
   hazır dağılımlar var: *Dengeli*, *En iyi* ve *Ekonomik*. OpenCode'da modelleri kendiniz seçersiniz.

![Ana sayfada program ve model seçimi](assets/screenshots/tr/home.png)

Uygulamanın neleri bulduğunu görmek için `./start.sh doctor` (Windows: `.\start.ps1 doctor`) çalıştırın. Bu komut
hiçbir modele istek göndermez.

**Neyi harcar?** Her çağrı, planınızın limitinden ya da o sağlayıcıdaki hesabınızdan düşer. Uygulama başlamadan önce
tahmini çağrı sayısını gösterir. Claude Code ve Codex'te, program bildiriyorsa kalan limitinizi de gösterir. Tek rapor
diliyle *Hızlı* bir araştırma normalde 6–8, *Derin* bir araştırma 12–20 çağrı yapar.

**Limit dolduğunda** veya oturumunuz kapandığında araştırma duraklar, o ana kadar yapılanlar saklanır. Sonra devam
ettirebilir ya da başka bir sağlayıcıyla sürdürebilirsiniz. Uygulama bu durumda kendiliğinden başka modele geçmez.

**Uygulama programı nasıl çalıştırır:**

- Her çağrı, boş bir klasörde yeni bir işlemdir. Modele hiçbir araç verilmez: dosya, kabuk ve web erişimi yoktur.
  MCP sunucularınız, eklentileriniz ve talimat dosyalarınız devre dışı kalır. Bu önemlidir, çünkü okuduğu metinler
  tanınmayan web sayfalarından gelir. Uygulama, bu şekilde çalıştırılamayan sürümleri kullanmayı reddeder.
- Uygulama oturum bilgilerinizi hiçbir zaman okumaz ve saklamaz; program kendi oturumunu kullanır. OpenCode için `opencode.json`
  dosyanızdaki model sağlayıcı bölümünü okuyup saklamadan OpenCode'a iletir.
- API anahtarları programın ortamından çıkarılır. Böylece orada tanımlı bir anahtar yanlışlıkla ücretlendirilmez.
- Yönetici kuralları ile programın kendi tuttuğu kayıtlar ve gönderdiği veriler uygulamanın denetiminde değildir.

**Bu tür kullanım için sağlayıcınızın koşullarına uymanız gerekir.** Koşullar farklıdır ve değişebilir; başlamadan önce
okuyun. Bu proje bağımsızdır; Anthropic, OpenAI ve OpenCode tarafından incelenmemiş ve onaylanmamıştır.

**Docker'da çalışmaz.** Konteyner, bilgisayarınızdaki programları başlatamaz. Onları kullanmak için uygulamayı doğrudan
bilgisayarınıza kurun.

**Neler denendi:**

- Claude Code: gerçek yanıtlarla denendi.
- Codex ve OpenCode: gerçek programlarla denendi, ama eksiksiz yanıtlar gerçek hizmetten değil, model sunucusunun yerine geçen
  yerel bir sunucudan geldi.
- Windows ve macOS: ikisi için de otomatik denetimler hazır, ama uygulamayı orada henüz kimse elle denemedi.

Çalışmayan bir şey olursa `doctor` çıktısıyla birlikte bir issue açın. Önce hesap adınızı ve klasör yollarını silin.

## Diğer modeller

![Sağlayıcı ayarları](assets/screenshots/tr/providers.png)

- **Ollama.** [ollama.com](https://ollama.com) adresinden kurun ve bir model indirin, örneğin `ollama pull qwen3:8b`.
  Ayarlar, belleğinize uygun bir model önerir.
- **Kendi sunucunuz.** LM Studio, llama.cpp veya vLLM gibi OpenAI uyumlu bir sunucu.
- **API anahtarı.** Anthropic, OpenAI, Google Gemini, Groq, DeepSeek veya OpenRouter. Anahtarı bir
  [`.env` dosyasına](#ayarlar-ve-veri-klasörü) yazın ya da ayarlarda girin; ayarlarda girilen anahtar bir ana parolayla
  şifrelenir. Parolayı uygulamayı her başlattığınızda yeniden girersiniz.

*Otomatik*, şu sırayla ilk kullanılabilir olanı alır: anahtarı olan bulut sağlayıcısı, kendi sunucunuz, Ollama. Bulut
sağlayıcısı ya da kendi sunucunuz hata verirse ve Ollama'da uygun bir model varsa uygulama onu kullanır ve bunu size
bildirir. Ollama'yı kendi ayarlarından kapatabilirsiniz.

## Özellikler

- **İkinci görüş.** Başka bir model, aynı iddiaları aynı kaynak bölümleriyle, ilk sonucu görmeden kontrol eder. Uygulama
  varsayılan olarak başka bir şirketin modelini arar. İki modelin ayrıştığı yerler raporda gösterilir. Aynı sonuca
  varmaları kanıt değildir: ikisi de aynı kaynağı yanlış okuyabilir.
- **Geri çekilen yayın uyarısı.** DOI'si olan yayınlar, Retraction Watch verilerini de içeren Crossref'te ve OpenAlex'te
  sorgulanır. Geri çekilenler işaretlenir ve alt sıralara iner. "Bildirim bulunamadı" yayının sağlam olduğu
  anlamına gelmez; uygulama denetleyemediği yayınları belirtir.
- **Arama kapsamı.** Aramayı yalnızca web veya akademik kaynaklarla, belirli sitelerle ya da bir dönemle sınırlayın.
- **Tahmin.** Başlamadan önce beklenen çağrı sayısını görürsünüz. Aynı türden üç araştırma tamamlandıktan sonra tahmin
  kendi araştırmalarınıza dayanır.
- **Arka planda çalışma.** Tarayıcı sekmesini kapatabilirsiniz. Uygulamanın kendisi kapanırsa araştırma sonradan
  sürdürülebilir.
- **Birden fazla rapor dili.** Rapor Türkçe, İngilizce, İspanyolca, Fransızca, Almanca, Arapça, Rusça ve Çince
  yazılabilir; bir araştırmada en çok beş dil seçilir. Arayüz Türkçe ve İngilizcedir.
- **Rapora sor.** Ek sorular yalnızca o araştırmanın kaynaklarından yanıtlanır.
- **Dışa aktarma.** PDF (yazdırma penceresinden), Markdown, HTML, BibTeX, RIS ve CSL-JSON.
- **Depo keşfi.** Neye ihtiyacınız olduğunu yazın; uygulama GitHub depolarını bulur, puanlar ve açıklar. Token
  gerekmez, ama token olmadan GitHub limitleri düşüktür.

Küçük ekranda da çalışır:

<img src="assets/screenshots/tr/phone.png" alt="Dar ekranda bir rapor" width="300">

## Kendi ajanınızdan kullanın (MCP)

Claude Code, Codex ve OpenCode bu uygulamayı bir araç olarak kullanabilir: kaynak arar, araştırma başlatır, biten raporları
okur, onlara soru sorar ve depo bulur. **Uygulama açık olmalıdır.**

Bilgisayarınıza uygun komutları *Ayarlar → MCP* bölümü gösterir. Bu depodan yapılan bir kurulumda macOS ve Linux için
şöyledir:

```bash
claude mcp add --scope user advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
codex mcp add advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
opencode mcp add advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
```

OpenCode 2'de `add` sözcüğünden sonra `--global` da gerekir. Windows'ta program
`.venv\Scripts\advanced-web-search.exe` yolundadır.

Ajan ayarları değiştiremez, anahtarları okuyamaz ve hiçbir şeyi silemez. Başlattığı araştırmalar uygulamada seçili modeli
kullanır, plan için onayınızı beklemez ve limitlerinizden düşer.

## Ayarlar ve veri klasörü

Başlamak için ayar yapmanız gerekmez. Anahtarlar ve diğer seçenekler için `.env.example` dosyasını `.env` adıyla
kopyalayıp düzenleyin, sonra uygulamayı yeniden başlatın.

Uygulama `.env` dosyasını şu yerlerden okur. Aynı ad birden fazla yerde varsa önceki yer geçerlidir; gerçek ortam
değişkenleri hepsinden önce gelir:

1. bu deponun klasörü (uygulamayı oradan çalıştırıyorsanız)
2. kullanıcı klasörü:
   - Linux: `~/.local/share/advanced-web-search`
   - macOS: `~/Library/Application Support/advanced-web-search`
   - Windows: `%LOCALAPPDATA%\advanced-web-search`
3. `AWSEARCH_DATA_DIR` başka bir yeri gösteriyorsa o veri klasörü

Uygulamayı başka bir klasörden başlatırsanız oradaki `.env` **okunmaz**, çünkü indirilmiş bir projeye ait olabilir. Hangi
dosyaların okunduğu ve verilerin nerede olduğu açılış çıktısında yazar.

**Veri klasöründe** veritabanı, indirilen modeller ve web isteklerinin önbelleği bulunur. Uygulama şunlardan ilk
uygun olanı kullanır:

1. `AWSEARCH_DATA_DIR`
2. eski bir sürümden kalan veritabanı varsa bu depodaki `data/`
3. yukarıdaki kullanıcı klasörü

Yedek almak için uygulamayı kapatın ve veri klasöründeki `lumina.db` dosyasını kopyalayın.

| Değişken | İşlevi |
| --- | --- |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` | Bulut modelleri. *Otomatik* bu sırayı izler. |
| `AWSEARCH_OLLAMA_BASE_URL`, `AWSEARCH_LOCAL_MODEL` | Ollama'nın adresi ve kullanılacak model |
| `AWSEARCH_CLI_CONCURRENCY` | Aynı programdan en çok kaç işlemin birlikte çalışacağı (varsayılan 2) |
| `TAVILY_API_KEY`, `BRAVE_API_KEY`, `AWSEARCH_SEARXNG_URL` | Ek web araması |
| `CORE_API_KEY` | CORE'da da arar |
| `OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY`, `GITHUB_TOKEN` | Bu hizmetlerde daha yüksek limit |
| `AWSEARCH_CONTACT_EMAIL` | Bazı akademik hizmetlerin istediği iletişim adresi. Web sayfaları dahil bütün kaynaklara giden isteklere eklenir. |
| `AWSEARCH_RERANK_MODEL` | Başka bir sıralama modeli, bkz. [Lisanslar](#lisanslar) |
| `HF_TOKEN` | Model indirmek için Hugging Face token'ı |
| `AWSEARCH_HOST`, `AWSEARCH_PORT`, `AWSEARCH_ALLOWED_HOSTS` | Uygulamanın dinlediği adres ve açılabileceği diğer adlar |
| `AWSEARCH_DATA_DIR`, `AWSEARCH_LOG_LEVEL` | Veri klasörü ve günlük ayrıntısı |

## Güvenlik ve gizlilik

**Uygulamayı internete açmayın. Giriş ekranı yoktur.** Uygulamaya ulaşabilen herkes araştırmalarınızı okuyabilir,
sizin hesabınızla araştırma başlatabilir ve ayarları değiştirebilir.

- `127.0.0.1` adresini dinler, yani başka bilgisayarlar ulaşamaz.
- Tanımadığı bir adla gelen istekleri ve başka sitelerden gelen API isteklerini reddeder. Böylece ziyaret ettiğiniz bir
  sayfa uygulamayı kullanamaz.
- **Aynı bilgisayarın diğer kullanıcıları**, uygulama çalışırken **ona ulaşabilir**. Bu sizin için sorunsa ortak bir
  bilgisayarda çalıştırmayın.
- Güvendiğiniz bir ağda başka bir cihazdan açmak için `AWSEARCH_HOST=0.0.0.0` yazın ve tarayıcıya girdiğiniz adı veya
  adresi `AWSEARCH_ALLOWED_HOSTS` değerine ekleyin. O zaman ağdaki herkes uygulamayı kullanabilir.
- Raporlarda başka sunuculardaki görseller yüklenmez, bağlantı olarak gösterilir. Çünkü görselin adresi dışarıya
  metin taşıyabilir.

**Bilgisayarınızdan neler çıkar:**

| Ne | Nereye |
| --- | --- |
| Sorunuzdan üretilen arama sorguları | Yukarıda sayılan akademik hizmetler. Web için DuckDuckGo, Brave, Mojeek, Startpage, Yahoo, Wikipedia ve Grokipedia gibi arama hizmetleri. Ayarladıysanız Tavily, Brave Search API, CORE veya SearXNG. |
| Bulunan kaynakların DOI'leri | Crossref, OpenAlex ve Unpaywall |
| Web sayfası ve PDF istekleri | Kaynakların siteleri. IP adresinizi görürler. |
| Sorunuz, kaynaklardan alınan bölümler ve rapor | Seçtiğiniz model ve ikinci görüş için seçtiğiniz model. Bilgisayarınızdaki Ollama ile bunlar dışarı çıkmaz. |
| Depo aramaları | GitHub |
| Yerel modellerin indirilmesi | Hugging Face |
| Yeni sürüm kontrolü | GitHub, yalnızca düğmeye bastığınızda |
| Fiyat listesinin indirilmesi (sizinle ilgili veri içermez) | GitHub. API anahtarı, kendi sunucunuz veya Ollama kullanıldığında LiteLLM kitaplığı yapar. `.env` içindeki `LITELLM_LOCAL_MODEL_COST_MAP=True` bunu kapatır. |

## Docker

Claude Code, Codex ve OpenCode Docker'da çalışmaz. Ollama, kendi sunucunuz veya bir API anahtarı kullanın. Docker ile
Compose 2.24 veya üstü gerekir.

**Hazır imaj.** [`docker-compose.user.yml`](docker-compose.user.yml) dosyasını boş bir klasöre koyun, gerekiyorsa
yanına bir `.env` ekleyin:

```bash
docker compose -f docker-compose.user.yml up -d
```

Sonra <http://localhost:8787> adresini açın. İki etiket var:

- `latest`: yayımlanmış en yeni sürüm. Dosya bunu kullanır.
- `edge`: `main` dalının güncel hâli.

> **Not (Aralık 2026):** Bu etiketlerle henüz sürüm yayımlanmadı. Yayımlanana kadar `latest`, burada anlatılanların
> çoğunu içermeyen eski bir imajdır; `edge` ise `main` dalının bir sonraki derlemesiyle oluşur. O zamana kadar imajı
> aşağıdaki gibi kendiniz derleyin.

**Güncellemek için:**

```bash
docker compose -f docker-compose.user.yml pull
docker compose -f docker-compose.user.yml up -d
```

Güncellemeler artık otomatik değil. Dosyanızda hâlâ `watchtower` hizmeti varsa dosyayı güncel olanla değiştirin ve bir
kez `docker compose -f docker-compose.user.yml up -d --remove-orphans` çalıştırın. Bu komut eski konteyneri kaldırır.

**Kendiniz derleyin** (bu deponun bir kopyasında):

```bash
docker compose up --build -d
```

Verileriniz `aws-data` biriminde durur; güncellemelerde ve `docker compose down` sonrasında korunur. `down` komutuna `-v`
eklerseniz silinir.

**Ollama.** Konteyner Ollama'yı bilgisayarınızda, `http://host.docker.internal:11434` adresinde arar. Linux'ta Ollama
varsayılan olarak yalnızca yerel bağlantıları kabul eder; bu yüzden Docker ağını da dinlemesini sağlamanız gerekebilir
(`OLLAMA_HOST`). Ya da bu deponun bir kopyasında Ollama'yı da konteynerde çalıştırın:

```bash
echo "AWSEARCH_OLLAMA_BASE_URL=http://ollama:11434" >> .env
docker compose --profile ollama up --build -d
docker compose exec ollama ollama pull qwen3:8b
```

Port yalnızca kendi bilgisayarınıza açıktır. Bunun nasıl değiştirileceği compose dosyasında yazar.

## Lisanslar

Uygulama [MIT lisanslıdır](LICENSE).

**Varsayılan sıralama modeli yalnızca ticari olmayan kullanım içindir.** `jina-reranker-v2-base-multilingual`,
CC-BY-NC-4.0 lisanslıdır. Ticari kullanım için Jina AI'dan lisans alın ya da **ilk araştırmadan önce** `.env` dosyasında
başka bir model seçin:

```bash
AWSEARCH_RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

Bu model çok dillidir, Apache 2.0 lisanslıdır ve yaklaşık 2,3 GB'tır. Bu uygulamayla denenmedi; puanlar farklı çıkabilir.
Seçtiğiniz model yüklenemezse uygulama varsayılana dönebilir. Emin olmak için veri klasöründeki `models_cache` klasörüne
bakın: adında `jina` geçen bir klasör olmamalıdır.

Embedding modeli `multilingual-e5-large` MIT lisanslıdır.

## Geliştirme

```bash
./setup.sh                                      # bir kez
uv run --locked --extra dev pytest -q           # backend testleri: ağ ve model kullanmaz
uv run --locked --extra dev ruff check .        # kod denetimi
.venv/bin/python scripts/dev.py                 # değişince kendini yenileyen backend ve arayüz, http://localhost:5173
python scripts/smoke_test.py ./start.sh         # kurulu uygulamayı başlatır, yanıt verdiğine bakar
```

`frontend/` klasöründe, [pnpm](https://pnpm.io) ile:

```bash
pnpm install --frozen-lockfile
pnpm run lint
pnpm run test
pnpm run check:i18n                             # her metnin Türkçesi ve İngilizcesi var mı
pnpm run build
pnpm exec playwright install chromium           # bir kez, sonraki satır için
pnpm run e2e                                    # sahte backend ile tarayıcı testi, önce derleme gerekir
```

| Klasör | İçerik |
| --- | --- |
| `backend/advanced_web_search/api` | HTTP API (FastAPI), istek denetimi, olay akışı |
| `…/graph` | Araştırma adımları (LangGraph), arka planda çalışma, depo keşfi |
| `…/llm` | Model sağlayıcıları; `agent_cli` Claude Code, Codex ve OpenCode'u çalıştırır |
| `…/sources`, `…/github` | Arama hizmetleri, tam metinler, geri çekilme sorgusu, GitHub |
| `…/retrieval`, `…/embeddings`, `…/scoring` | Yerel arama, yerel modeller, kaynak puanları |
| `…/db` | SQLite şeması, geçişler ve sorgular |
| `frontend/src` | Web sayfası (React, Vite, Tailwind); metinler `lib/i18n` içinde |
| `tests`, `frontend/e2e` | Backend testleri, tarayıcı testi |

API belgeleri, uygulama açıkken `/docs` adresindedir. Değişiklikler [CHANGELOG](CHANGELOG.md) dosyasında (İngilizce).
