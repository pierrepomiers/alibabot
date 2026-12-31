# Alibabot — Contexte projet pour Claude

> Document de référence pour Claude Code. À lire avant toute intervention.

## 🏁 Statut projet

**Alibabot est en production**, l'écosystème complet est livré.

Pipeline opérationnel :
1. Cron hebdomadaire (lundi 2h UTC) → scrape 4 fournisseurs (~1226 items)
2. Normalisation des variantes (size + color, FR→EN, TitleCase)
3. Snapshot pending dans Supabase
4. Validation manuelle via le frontend (vue Validation)
5. Catalogue actif consultable (vue Catalogue avec filtres facettés, recherche, scroll infini, pastilles couleur, pills tailles)
6. Bouton "Ajout devis/cmd" sur chaque carte produit
7. Modal d'ajout : sélection variante + sélection devis/commande Odoo
8. Détection auto du mode informatif (commandes `state='sale'` → qty=0, prix=0)
9. POST garybot-api → 3 lignes Odoo créées (1 produit + 2 notes)

URLs en production :
- Frontend : https://pierrepomiers.github.io/alibabot/
- API alibabot : https://alibabot.onrender.com
- API garybot (Odoo) : https://garybot-api.onrender.com
- Supabase project : wmlxljwabqpiosvhmmmd

Phases livrées : 1, 2A, 2B, 2C, 3A, 3B, 3B+, 3B++.1, 3B++.1bis, 3B++.3, 3C, 3D, 3E, 3F.

Backlog (non urgent) :
- Variantes Viral via fetch fiche produit (couverture +30%)
- Cross-filter facets (compteurs intelligents)
- Comparateur multi-fournisseurs (même produit chez plusieurs)
- Renommer `garybot-api` → `notox-odoo-api` (cohérence)

## 1. Qui / Quoi

**Alibabot** = catalogue multi-fournisseurs de matériel de surf pour NOTOX (GREEN WAVE SAS, Anglet).
3ème repo de l'écosystème, après `garybot` (frontend) et `garybot-api` (backend Odoo).

Nom inspiré d'Ali Baba (le marchand des Mille et Une Nuits qui ouvre la caverne aux trésors).

## 2. État actuel — Phase 2B

CLI scraping ✅ + Supabase persistence ✅ + cron mensuel ✅ + **API FastAPI sur Render ✅**.

L'API expose les snapshots (list, detail, diff, accept, reject) et le catalogue actif (filtres riches + facettes).
Auth via header `x-api-secret`. Déployée sur Render plan Starter (payant, pas de mise en veille), auto-deploy on push main.

### API endpoints

| Méthode | Route | Auth | Description |
|---|---|---|---|
| GET / HEAD | `/health` | non | Keep-alive (UptimeRobot) + ping Supabase en arrière-plan (cf. 5ter) |
| GET | `/config` | non | Diagnostic env vars (sans révéler les valeurs) |
| GET | `/snapshots` | oui | Liste paginée (filtre `?status=`, `?limit=`) |
| GET | `/snapshots/{snapshot_id}` | oui | Détail (avec error_log complet) |
| GET | `/snapshots/{snapshot_id}/diff?detail=full\|summary` | oui | Diff vs snapshot actif |
| POST | `/snapshots/{snapshot_id}/accept` | oui | Active ce snapshot, archive l'ancien |
| POST | `/snapshots/{snapshot_id}/reject?reason=...` | oui | Rejette ce snapshot |
| POST | `/snapshots/{snapshot_id}/restore` | oui | Réactive un snapshot `archived` comme actif (refuse 400 si non-archived) |
| GET | `/catalog/active` | oui | Liste paginée + filtres riches |
| GET | `/catalog/active/facets` | oui | Compteurs par fournisseur / marque / catégorie |
| POST | `/admin/purge` | oui | Trigger purge_old_snapshots manuel |

## 3. Catégories métier (whitelist stricte)

Seules ces catégories sont conservées :
- `fins` — Dérives (single, twin, thruster, quad, longboard, twinzer)
- `leashes` — Leashes (surf, longboard, foil, bodyboard)
- `pads` — Traction pads
- `covers` — Housses de planches
- `transport` — Sangles, racks, soft racks, protections de toit

**Tout item hors de cette liste est rejeté** par `BaseScraper._validate_item()` et loggé en erreur de type `category_rejected`.

## 4. Architecture (cible finale)

```
Phase 1 : CLI → snapshots/*.json
Phase 2 : GitHub Actions cron nocturne → Supabase pending → FastAPI sur Render → validation manuelle
Phase 3 : Frontend GitHub Pages → filtres + injection lignes devis Odoo via XML-RPC
```

## 5. Source unique de vérité : `config/suppliers.yaml`

**Toute la configuration des fournisseurs/collections est dans ce fichier YAML.**

Modèle :
```yaml
allowed_categories: [fins, leashes, pads, covers, transport]
suppliers:
  <slug>:
    name: ...
    type: shopify | prestashop
    base_url: ...
    rate_limit_seconds: ...
    default_brand: ... | null
    collections:
      - handle: ... (Shopify) | path: ... (PrestaShop)
        category: fins | leashes | pads | covers | transport
        subcategory: ... | null
```

Pour ajouter un fournisseur Shopify : juste ajouter une entrée YAML, **pas de code**.
Pour ajouter une nouvelle plateforme : créer un nouveau scraper dans `alibabot/scrapers/`, l'enregistrer dans `registry.py`.

## 4bis. Stockage Supabase

- Project URL : `https://wmlxljwabqpiosvhmmmd.supabase.co`
- Tables : `catalog_snapshots`, `catalog_items`
- Vue : `catalog_active_items`
- Function : `purge_old_snapshots()` (purge `rejected` + `pending` > 7 jours, `archived` > 60 jours)
- Auth : `service_role` key (bypass RLS, OK pour le cron interne)
- RLS activé mais sans policies anon → DB privée par défaut (Phase 2B ajoutera les policies pour l'API)

## 5bis. Workflow opérationnel (Phase 3B+ updated)

| Évènement | Effet |
|---|---|
| Cron hebdomadaire (lundi 2h UTC) | Scrape les 4 fournisseurs, push snapshot status=pending |
| `workflow_dispatch` (bouton GitHub) | Trigger manuel à la demande |
| `alibabot push-snapshot file.json` | Push manuel local → Supabase |
| `alibabot list-snapshots` | Liste les snapshots Supabase |
| Auto-purge | rejected/pending > 7j, archived > 60j |
| Fournisseur à 0 item | Snapshot sauvegardé, puis workflow en échec (erreur nommant le fournisseur) |
| Dernier commit > 40 jours | Commit daté sur `main` après le scrape (cf. 5ter) |
| Restore | Réactive un snapshot archived comme actif (UI ou API) |

## 5ter. Keep-alive

**Cron GitHub** — GitHub désactive les crons d'un dépôt public après 60 jours sans activité. Le job `keepalive` (`.github/scripts/keepalive.sh`) met à jour `.github/keepalive` sur `main` si le dernier commit a plus de 40 jours :
- commit marqué `[skip render]` (pas de redéploiement de l'API) ;
- lancé dès que le snapshot est sauvegardé (output `snapshot_saved`), **même si le job `scrape` échoue ensuite** à cause d'un fournisseur à 0 item. Pas de commit si le scrape plante avant la sauvegarde ;
- seul ce job a `contents: write` ; `scrape` reste en lecture seule. Si `main` devient protégée, ce push sera à revoir.

**Supabase** — Le free tier Supabase met le projet en pause après ~7 jours sans activité. Deux moniteurs UptimeRobot, à garder tous les deux :

| Moniteur | Fréquence | Rôle |
|---|---|---|
| `alibabot.onrender.com/health` | 5 min | Surveille l'API et déclenche le ping Supabase de secours |
| « Supabase Alibabot keep-alive » | 1 h | Keep-alive Supabase principal |

Le ping de secours : `/health` lance en arrière-plan `GET /rest/v1/catalog_snapshots?select=id&limit=1` (`api/keepalive.py`, même logique que garybot-api) :
- max 1 fois toutes les 6 h après un 200, nouvel essai au plus tôt 15 min après un échec (état en mémoire) ;
- `/health` répond toujours 200 immédiatement, même si Supabase est KO ;
- logs : `[SUPABASE] ✓ HTTP 200` ou `✗ HTTP <code>` / `✗ <type d'erreur>`, jamais la clé ;
- le ping évite la pause mais ne réveille pas un projet déjà en pause (→ « Restore » dans le dashboard Supabase).

## 6. Conventions

- **Python 3.11+** uniquement
- **httpx async** partout
- **Pydantic v2** pour valider toutes les données
- **Rich** pour l'output CLI
- **Erreurs non bloquantes** : un scraper qui échoue partiellement remplit `self.errors` mais ne casse pas les autres
- **Rate-limiting poli** : configurable par fournisseur, 3s pour Cloudflare (FCS), 1-1.5s sinon
- **Pas de scraping authentifié** : prix publics uniquement
- **Pas de Playwright** en Phase 1

## 6bis. Normalisation des variantes (Phase 3B++.1 + bis)

Module `alibabot/normalizers/` qui standardise `size` et `color` à partir de :

- **Shopify (FCS, Surf Lounge)** : mapping des clés (`Size/Colour/TAILLE/COULEUR/Couleurs/etc.`) → `size/color`.
- **Shopify Deflow** : pas de variantes de couleur Shopify (chaque coloris = produit séparé). Couleur extraite **depuis le nom du produit** via la même heuristique que Viral. Stocké dans `CatalogItem.inferred_options` au niveau item.
- **Viral PrestaShop** : pas de variantes structurées. Extraction depuis le nom (whitelist couleurs + regex tailles).

Les **valeurs sont canonicalisées** dans `normalizers/values.py` :
- Couleurs : FR→EN (`Noir → Black`, `Bleu → Blue`, …) + Title Case (`BLACK SILVER → Black Silver`)
- Tailles : préservation des formats (`M`, `XL`, `9'0''`, `200 x 50 cm`) + Title Case sinon (`MEDIUM → Medium`)

Les `options` brutes sont préservées dans le champ original ; les valeurs canonicalisées vivent dans `normalized_options` (variantes Shopify) et `inferred_options` (item, pour Viral et Deflow).

**Fin system** (depuis Phase 3G.1) : pour les items `category=fins`, un champ supplémentaire `inferred_options.fin_system` est extrait depuis les tags FCS (`Category:Thruster`, etc.) ou le nom du produit (`Dérives Thruster - ...`). Valeurs canoniques : Thruster, Quad, Twin, Single, Twinzer, Trailer, Keel, Longboard. Filtrable via `/catalog/active?fin_system=Thruster`, compteur dans `/catalog/active/facets`.

Pour mesurer la qualité : `alibabot validate-normalizer snapshots/<file>.json`

## 6ter. Variables d'environnement

| Var | Où | Rôle |
|---|---|---|
| `SUPABASE_URL` | GitHub Actions secret + Render env + `.env` local | URL projet Supabase |
| `SUPABASE_SERVICE_ROLE_KEY` | GitHub Actions secret + Render env + `.env` local | Auth bypass RLS |
| `API_SECRET` | Render env + `.env` local | Header `x-api-secret` attendu (= `alibabot2026`) |

## 7. Comment tester

```bash
python -m unittest discover -s tests   # tests unitaires, sans réseau ni Supabase
alibabot list-suppliers
alibabot scrape-one deflow
cat snapshots/<timestamp>.json | jq '.stats'
cat snapshots/<timestamp>.json | jq '.items[0]'
cat snapshots/<timestamp>.json | jq '.errors[:5]'
```

## 7bis. Frontend (Phase 3A)

Localisation : `frontend/`. Vanilla JS monolithe, pas de build.

### Auth

Supabase email/pass. Le client utilise la clé `anon public` (jamais la `service_role`). RLS protège la DB côté backend ; le frontend appelle l'API alibabot avec le JWT du user en `Authorization: Bearer ...` plus le `x-api-secret`.

### Vues actuelles

- `S.view = "login"` : formulaire email/pass
- `S.view = "snapshots"` : liste des snapshots
- `S.view = "diff"` : diff détaillé + accept/reject
- `S.view = "catalog"` : grille produits + sidebar facettes + scroll infini

### Vues à venir

- Phase 3D : modal "ajouter au devis Odoo"

### Phase 3B : Vue catalogue

Onglet "Catalogue" en plus de "Validation" dans le header. `S.view` peut être `"snapshots" | "diff" | "catalog"`.

Sidebar gauche (250px, sticky) : facettes (fournisseur, catégorie, marque, **couleurs**, **tailles**), inputs prix min/max, checkbox "en stock uniquement", bouton "Réinitialiser les filtres".

Zone centrale : barre de recherche (debounce 300ms), dropdown de tri, grille de cartes responsive (`auto-fill, minmax(200px, 1fr)`), scroll infini via `IntersectionObserver` sur `#catalog-sentinel`.

Filtres backend supportés : `supplier`, `category`, `subcategory`, `brand`, `in_stock`, `q`, `min_price`, `max_price`, `color`, `size`.
Tri : `sort=name|price|brand|in_stock|recent` + `direction=asc|desc` (cf. `ALLOWED_SORTS` dans `api/services/catalog_service.py`).

Facettes pour Phase 3B = **globales** (sur tout le snapshot avec filtres autres que color/size appliqués). Les facettes color/size acceptent `?color=…&size=…` pour symétrie API mais ne sont **pas** appliquées au calcul des compteurs (pour pouvoir basculer d'une couleur à l'autre sans que la sélection courante n'aspire les compteurs). L'amélioration "cross-filter facets" complète est reportée plus tard si besoin.

### Phase 3D : Bouton "Ajouter au devis"

Sur les cartes du catalogue, un bouton "+ Ajouter au devis" est rendu mais reste invisible (`opacity: 0`) tant que la souris n'est pas sur la `.product-card` (`:hover` ou `:focus-within`). Il n'apparaît que pour les items qui ont à la fois un `id` et un prix (celui d'au moins une variante, ou `price_eur` sans variante).

Au clic : modal `S.modal` qui :
- Affiche le produit (image, marque, nom, prix TTC, fournisseur)
- Si `>1` variante (`variants[]`) : liste obligatoire des variantes réelles (`title` complet, prix, stock), sans présélection, disponibles d'abord. Recherche au-delà de 10 variantes (sans casse ni accents, mots dans n'importe quel ordre)
- Variante en rupture : sélectionnable, avec avertissement. Variante sans prix : visible, non sélectionnable
- Si 1 seule variante : retenue d'office, sans liste (même avertissement si rupture)
- Prix affiché/envoyé = celui de la variante, **jamais `item.price_eur`** (prix minimum) pour un produit à variantes ; `variant` = `title` complet (`Default Title` jamais envoyé)
- Produits sans `variants[]` (Viral) : `item.price_eur` + couleur/taille issues de `inferred_options`
- Cartes : « dès X € » si les prix varient, calculé sur les variantes disponibles (toutes si tout est en rupture). Le tri et le filtre prix de l'API restent sur `price_eur`
- Dropdown des 50 derniers `sale.order` draft (chargés via `garybot-api/orders/draft`, mis en cache `S.draftsLoaded` pour la session)
- Pré-sélectionne le dernier devis utilisé (`S.lastSelectedOrderId`)
- Devis cible (numéro + client) toujours visible dans le pied fixe, à côté du bouton d'ajout ; sans devis, le bouton est bloqué et le pied indique pourquoi

Au submit : `POST garybot-api/orders/{id}/lines` (cf. Phase 3C garybot-api) qui crée 3 lignes Odoo (1 produit générique + 2 notes). Le bouton submit est désactivé pendant la requête pour éviter le double-clic.

Toast de confirmation/erreur (`S.toast`) en bas de page (3 s auto, dismissible). Classe `.toast-bottom` distincte du `.toast` historique (top, erreur globale).

URL et auth de garybot-api : `CONFIG.garybotApiUrl` + `CONFIG.apiSecret` (= `alibabot2026`). Le secret doit être présent dans `API_SECRETS` côté garybot-api Render.

Note : le total du devis Odoo n'est pas recalculé immédiatement après création — Odoo le recalcule à l'ouverture du devis dans son UI (workflow normal puisque l'édition fine se fait dans Odoo, pas dans GaryBot).

### Phase 3E : Mode informatif (commandes Shopify validées)

Quand l'utilisateur sélectionne dans le modal une commande Odoo déjà validée (`state='sale'`), le mode "ligne informative" s'active **automatiquement** :
- Préfixe 🔒 dans le dropdown pour distinguer drafts et commandes validées
- Bandeau bleu sous le dropdown explique que prix=0 et n'affectera pas le total
- Bouton submit devient "Ajouter (ligne info)"
- Toast de confirmation différent (ℹ️ au lieu de ✅)

Le backend (`garybot-api`) détecte le mode automatiquement via le `state` de l'order. Le frontend n'envoie pas de flag explicite ; il lit juste `informative_mode` dans la réponse pour adapter le toast.

Cas d'usage : commandes Shopify "boitier custom" où Bernabot crée 1 seule ligne globale dans Odoo, et Pierre détaille le contenu pour l'atelier sans toucher au total facturé.

### Phase 3B++.3 : Variantes UI

**Affichage** : pastilles couleur (avec tooltip) + pills tailles sur chaque carte produit.
- Seules les variantes `available: true` sont affichées
- Mapping nom de couleur → hex dans `COLOR_HEX` (frontend uniquement)
- Couleurs composées (ex: `Black / Grey`) : on prend la première pour la pastille (`split(/[\/&]/)[0]`)
- Source des couleurs/tailles : `CatalogItem.inferred_options` (Viral, Deflow item-level) **ou** `CatalogVariant.normalized_options` quand `available=true` (FCS, Surf Lounge)

**Filtres sidebar** : sections "Couleurs" (avec pastille) et "Tailles" (limite 8, "Voir toutes" sinon).
- API : `/catalog/active?color=Black&size=M`
- `/catalog/active/facets` retourne `colors[]` et `sizes[]` (top 50 chacun)

**Filtrage variant-aware** : le filtre `color`/`size` couvre désormais à la fois `inferred_options` (Viral, Deflow item-level) ET `variants[].normalized_options` (FCS, Surf Lounge, Deflow variants Shopify). Quand un filtre variant est actif, l'API charge tous les items matchant les autres filtres puis applique le filtrage Python en mémoire avant pagination. Performance OK jusqu'à ~5000 items ; au-delà, envisager une fonction SQL custom.

**Badge fin_system** (depuis Phase 3G.2) : pour les items `category=fins` ayant `inferred_options.fin_system`, un petit badge bleu affichant le system (Thruster, Quad, etc.) apparaît à côté du badge fournisseur. Filtrable via la sidebar (section "Système de dérive", visible uniquement quand `filters.category === "fins"`). Auto-reset du filtre quand on quitte la catégorie fins.

### URL de la page

GitHub Pages : `https://pierrepomiers.github.io/alibabot/` (publication via dossier `/docs`).

## 8. Suivi des tâches

`todo-items.md` à la racine du repo. À mettre à jour à chaque session de travail.
