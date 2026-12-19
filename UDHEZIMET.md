# Boti i zbritjeve – East Gate

Boti kontrollon çdo 2 orë zbritjet online (për Maqedoninë) të **Reserved, Mohito, House, Cropp, Sinsay dhe Zara** dhe i dërgon në 3 grupe Telegram – **femra, meshkuj, fëmijë** – me foto, çmimin e vjetër → të ri dhe linkun direkt te produkti.

Krejt është falas. Nuk ju duhet kompjuteri ndezë.

---

## Hapi 1 – Boti në Telegram (5 min)

1. Në Telegram kërkoni **@BotFather** (me shenjën e kaltër) → shkruani `/newbot`.
2. Jepni emrin (p.sh. `Zbritjet Familja`) dhe username që mbaron me `bot`.
3. BotFather ju jep një **token** (p.sh. `123456789:AAH...`). Ruajeni – **mos ia jepni askujt**.
4. Krijoni **3 grupe** në Telegram, p.sh. *Zbritjet Femra*, *Zbritjet Meshkuj*, *Zbritjet Fëmijë*, dhe shtoni familjen.
5. Shtojeni botin në secilin grup.
6. Në secilin grup shkruani njëherë komandën përkatëse:
   - në grupin e femrave: `/femra`
   - në grupin e meshkujve: `/meshkuj`
   - në grupin e fëmijëve: `/femije`

   (Boti përgjigjet në kontrollimin e radhës, deri në 2 orë – ose menjëherë nëse e nisni me dorë, shih Hapin 3.)

## Hapi 2 – GitHub (10 min)

1. Krijoni llogari falas në **github.com**.
2. Lart djathtas **+** → **New repository** → emri p.sh. `zbritjet` → zgjidhni **Private** → **Create repository**.
3. Klikoni **uploading an existing file** dhe tërhiqni (drag & drop) **krejt përmbajtjen e folderit** `zbritjet-bot` (edhe folderin `.github`) → **Commit changes**.
   - Nëse folderi `.github` nuk ngarkohet: **Add file → Create new file**, shkruani si emër `.github/workflows/zbritjet.yml`, ngjitni përmbajtjen e atij file-i dhe ruajeni.
4. **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `TELEGRAM_BOT_TOKEN`
   - Secret: tokeni nga BotFather → **Add secret**

## Hapi 3 – Nisja

1. Shkoni te **Actions** → nëse pyet, klikoni **I understand… enable workflows**.
2. Zgjidhni **Zbritjet East Gate** → **Run workflow** → **Run workflow**.
3. Pas ~1 minute grupet marrin mesazhin "✅ Ky grup tash merr njoftimet…".
4. Nisni edhe njëherë **Run workflow** → boti ruan zbritjet aktuale dhe shkruan "🤖 Boti filloi!".
   Nga ky moment, njoftohet vetëm për produktet që **dalin rishtas** në zbritje (ose që u ulen edhe më shumë).

Pastaj punon vetë çdo 2 orë.

---

## Ndryshime të mundshme

- **Më shpesh/rrallë:** te `.github/workflows/zbritjet.yml` ndryshoni `*/2` (orë) – p.sh. `*/1` për çdo orë.
- **Vetëm zbritje të mëdha:** shtoni secret `ZBRITJA_MIN` me vlerë p.sh. `30` (është i lidhur tashmë në workflow).
- **Dyqane të tjera:** më thoni dhe i shtoj.

## Shënime

- Çmimet janë nga shitoret **online** për Maqedoninë – zakonisht të njëjtat zbritje si në dyqanet e East Gate, por jo gjithmonë 100%.
- Nëse një dyqan e ndryshon faqen e vet, mund të duhet rregullim i vogël i skriptit.
- Në një kontrollim dërgohen maksimum 40 produkte me foto për grup (më të mëdhatë zbritje të parat); për të tjerat vjen një mesazh përmbledhës.
