# EmileTipe — détecter des exoplanètes dans les données de Kepler

Le but du projet est de comparer deux méthodes de détection :

1. le Box Least Squares (BLS), méthode classique conçue spécialement pour rechercher des transits planétaires ;
2. un réseau de neurones.

> Sur un ensemble réaliste contenant très peu de systèmes planétaires, environ 1 %, un réseau de neurones retrouve-t-il davantage de planètes que le BLS sans produire trop de fausses alertes ?

> Un réseau de neuronnes est-il plus optimisé énergétiquement et en temps de calcul ?

Les deux méthodes seront testées sur un dataset de 3 000 systèmes.

Le [site web](https://tcrouzet.github.io/EmileTipe/) permet d'examiner les résultats.


## Vue d'ensemble

Avant d'entrer dans les détails, voici la chaîne de traitement :

```text
Lumière d'une étoile
        │
        ▼
Mesures Kepler : date + flux lumineux
        │
        ▼
Fichiers FITS
        │
        ├──────────────► catalogues NASA ──► label (planète ou pas)
        │                                      │
        ▼                                      │
Nettoyage et normalisation                     │
        │                                      │
        ▼                                      │
Recherche d'une baisse périodique du flux      │
        │                                      │
        ▼                                      │
Score puis décision détecté/non détecté        │
        │                                      │
        └──────── comparaison au label ◄───────┘
```

## 1. Que mesure le télescope Kepler ?

### 1.1 Une étoile devient une série de nombres

Du 7 mars 2009 (date de son lancement) au 30 octobre 2018, Kepler a observé continuellement 200 038 étoiles et a trouvé au moins une plantète autour de 1 968, soit dans 0,98 % des cas. 

Pour chaque étoile, le télescope mesure la lumière reçue à intervalles réguliers. Une observation élémentaire peut être représentée par un couple :

```text
(date de la mesure, flux lumineux mesuré)
```

En répétant la mesure, on obtient une série temporelle :

```text
(t₁, F₁), (t₂, F₂), …, (tₙ, Fₙ)
```

où :

- `tᵢ` est la date de la mesure numéro `i` ;
- `Fᵢ` est le flux reçu à cette date ;
- `n` est le nombre de mesures disponibles.

[Voir l'exemple](https://tcrouzet.github.io/EmileTipe/example.html)


### 1.2 Les transits

Une planète n'émet presque pas de lumière visible par rapport à son étoile. Mais si son orbite est correctement orientée, elle peut passer devant l'étoile vue depuis le télescope. Elle masque alors une partie de la surface lumineuse : c'est un transit.

On note :

- `F₀` le flux habituel hors transit ;
- `Fₜ` le flux mesuré pendant le transit ;

La profondeur d’un transit mesure la baisse relative de luminosité :

```text
profondeur = (F₀ - Fₜ) / F₀
```

Plus cette baisse est faible, plus elle est difficile à distinguer du bruit.


### 1.3 Les trois informations caractéristiques d'un transit

Une suite de transits est principalement décrite par trois nombres :

| Grandeur | Symbole | Signification |
|---|---:|---|
| période | `P` | temps entre deux transits successifs |
| époque | `t₀` | date choisie comme centre d'un transit |
| durée | `D` | temps écoulé entre le début et la fin du transit |

Les centres des transits doivent se trouver approximativement aux dates :

```text
t₀, t₀ + P, t₀ + 2P, …, t₀ + kP
```

### 1.4 Certaines planètes ne produisent pas un signal visible

Une planète peut être absente de la courbe ou impossible à détecter :

- son orbite ne passe pas devant l'étoile depuis notre ligne de visée ;
- son transit est trop peu profond par rapport au bruit ;
- sa période est trop longue pour observer plusieurs passages ;
- un transit tombe dans une interruption des observations ;
- l'étoile possède elle-même des variations de luminosité ;
- le prétraitement peut atténuer le signal.


## 2. Construire les datasets depuis les données NASA

Le même code construit deux datasets séparés :

- `kepler_3000`, utilisé uniquement pour comparer les méthodes sur 3 000 étoiles ;
- `kepler_training`, utilisé pour entraîner et valider le réseau de neurones sur 3 000 autres étoiles.

```bash
./download_3000.sh
./downlaod_training.sh
```

### 2.1 Quelles données sont téléchargées ?

[`script/dataset/build_manifest.py`](script/dataset/build_manifest.py) envoie trois requêtes HTTP à la NASA Exoplanet Archive, à l'adresse `https://exoplanetarchive.ipac.caltech.edu/TAP/sync`. Chaque requête donne le nom de la table, les colonnes demandées et le format de réponse (`format=csv`). Les tables viennent de la version DR25 des catalogues Kepler. La colonne `kepid` est l'identifiant de l'étoile et permet de rapprocher les listes.

1. Planètes confirmées : table `q1_q17_dr25_koi`, uniquement les lignes marquées `CONFIRMED` par le catalogue. Le CSV contient six colonnes : `kepid` (étoile), `kepoi_name` (identifiant du signal étudié), `kepler_name` (nom de la planète), `koi_period` (temps entre deux transits, en jours), `koi_time0bk` (date d'un transit de référence, en jours selon l'origine de temps de Kepler) et `koi_duration` (durée du transit, en heures). Le serveur ne filtre pas les périodes à 30 jours : le script s'en charge ensuite.
2. Signaux repérés par Kepler : un TCE (*Threshold Crossing Event*) est une suite de baisses de luminosité à intervalles réguliers qui dépasse le seuil de détection automatique. Ce signal ne suffit pas à confirmer une planète. Dans la table `q1_q17_dr25_tce`, le script télécharge seulement les identifiants `kepid` de ces étoiles signalées pour les écarter du groupe témoin.
3. Catalogue stellaire de Kepler : la table `q1_q17_dr25_ks` de la NASA Exoplanet Archive répertorie les étoiles observées par la mission. Le script en télécharge un extrait CSV avec deux colonnes : `kepid` (identifiant de l'étoile) et `st_quarters` (périodes où elle a été observée).

Un quarter est un bloc d'observation de Kepler. Le catalogue indique quels blocs existent pour chaque étoile ; leur durée se lit dans les dates du fichier FITS. Les quarter Q2 à Q16 sont d'enviton 3 mois. Q1 et Q17 sont plus courts : ils ont duré environ un mois chacun. [Manuel Kepler](https://archive.stsci.edu/kepler/manuals/Data_Characteristics.pdf)


### 2.2 Comment le projet construit les jeux de données

1. Étoiles avec une planète confirmée (`CONFIRMED`). Le script retient les étoiles qui hébergent au moins une planète confirmée dont la période ne dépasse pas 30 jours. Il conserve les paramètres connus du transit pour vérifier ensuite si la méthode a retrouvé le bon signal.
2. Étoiles témoins (`CONTROL`). Dans le catalogue stellaire, le script garde les étoiles sans signal détecté par Kepler et sans planète confirmée.

`CONTROL` signifie ici « pas de signal catalogué », pas « aucune planète ». Ce test ne mesure pas la capacité des méthodes à rejeter les faux positifs déjà catalogués, puisqu'ils sont écartés des témoins.

Dans les deux groupes, on ne retient que les étoiles qui ont des courbes pour trois périodes d'observation consécutives (quarters). On préfère Q4–Q6, sinon on choisit le bloc consécutif le plus proche.

MAST (*Mikulski Archive for Space Telescopes*) est l'archive qui conserve et fournit les fichiers de Kepler. Le catalogue stellaire indique les périodes observées ; on écarte aussi les fichiers que [MAST signale comme absents](https://archive.stsci.edu/kepler/missing_lc.html).

Le profil de comparaison contient 30 étoiles `CONFIRMED` et 2 970 étoiles `CONTROL` (on se place dans la situation réelle de 1% de systèmes planétaires détectés). Le profil d'entraînement contient 1 500 étoiles de chaque classe, réparties entre entraînement et validation. Il exclut les 3 000 identifiants du profil de comparaison afin que le réseau ne s'entraîne jamais sur les étoiles qui serviront à l'évaluer.

Le script écrit un seul fichier : `manifest.csv`, la liste des étoiles sélectionnées, de leurs labels et des transits connus.

Le manifeste de comparaison doit être construit en premier, car sa liste d'étoiles est exclue du manifeste d'entraînement.


### 2.3 Télécharger les courbes de lumière

Une courbe de lumière est la suite des mesures de luminosité d'une étoile au fil du temps. [`script/dataset/download_fits.py`](script/dataset/download_fits.py) lit le manifeste et télécharge chez MAST les fichiers FITS qui contiennent ces mesures de Kepler :


Le script télécharge les trois fichiers `*_llc.fits` indiqués dans la colonne `quarters` du manifeste. Le fichier est téléchargé en entier ; le projet lit ensuite `TIME`, date de la mesure, `PDCSAP_FLUX`, flux corrigé par Kepler, et `SAP_QUALITY`, indicateur des problèmes connus pour cette mesure.

Les fichiers sont rangés dans `data/<dataset>/fits/<kepid>/`. 


### 2.4 Fichiers obtenus

Chaque ligne de `manifest.csv` contient notamment l'identifiant Kepler de l'étoile, son label, sa partition, le nom des planètes confirmées ainsi que la période, la date et la durée de leurs transits. Ces informations servent à vérifier les résultats ; elles ne sont pas fournies aux méthodes de détection.

Voici un extrait réel des deux dossiers, avec une étoile par jeu :

```text
data/kepler_3000/
├── manifest.csv         étoiles et labels de comparaison
├── fits/                courbes de lumière rangées par étoile
│   └── 011348997/       étoile 11348997, qui héberge Kepler-1089 b
│       ├── kplr011348997-2010078095331_llc.fits  période d'observation 4
│       ├── kplr011348997-2010174085026_llc.fits  période d'observation 5
│       └── kplr011348997-2010265121752_llc.fits  période d'observation 6
└── download_status.csv  état des téléchargements

data/kepler_training/
├── manifest.csv         étoiles et labels d'entraînement
├── fits/                courbes de lumière rangées par étoile
│   └── 005031857/       étoile 5031857, qui héberge Kepler-1755 b
│       ├── kplr005031857-2010078095331_llc.fits  période d'observation 4
│       ├── kplr005031857-2010174085026_llc.fits  période d'observation 5
│       └── kplr005031857-2010265121752_llc.fits  période d'observation 6
└── download_status.csv  état des téléchargements
```

Le nom du sous-dossier est l'identifiant `kepid` écrit sur neuf chiffres, avec des zéros à gauche si nécessaire. Dans le nom du fichier, le code après le tiret identifie la période d'observation et `llc` indique une courbe de lumière à cadence longue.


## 3. Prétraitement d'une courbe

Le prétraitement commence avec les fichiers FITS déjà téléchargés. Il ne construit pas le dataset et ne télécharge rien.

Kepler a déjà corrigé dans `PDCSAP_FLUX` plusieurs effets provoqués par l'instrument et le satellite. Le projet part de ce flux corrigé, pas du signal électrique totalement brut du détecteur.

Avant te tester les méthodes, le projet applique exactement le même traitement à toutes les étoiles du dataset :

1. `read_kepler_fits_system` dans [`script/dataset/read_curves.py`](script/dataset/read_curves.py) ouvre les trois fichiers FITS inscrits dans le manifeste pour cette étoile ;
2. il lit les colonnes `TIME`, `PDCSAP_FLUX` et `SAP_QUALITY` ;
3. il retire les mesures dont `SAP_QUALITY` n'est pas nul ainsi que les temps ou flux manquants et infinis ;
4. il normalise chaque quarter avec `flux relatif = PDCSAP_FLUX / flux médian du quarter − 1` ;
5. il rassemble les trois quarters consécutifs, trie les mesures par date réelle et conserve les interruptions d'observation ;
6. Faire ressortir les baisses brèves. La luminosité d'une étoile peut changer lentement sur plusieurs jours, alors qu'un transit dure souvent quelques heures. Pour chaque mesure, [`preprocess_flux`](script/dataset/preprocessing.py) prend la médiane d'environ 100 mesures voisines (environ deux jours sans interruption). Cette valeur du milieu donne le niveau de lumière habituel à cet endroit de la courbe. En soustrayant ce niveau, on atténue la variation lente pour mieux voir les creux brefs.
7. Savoir si un creux ressort du bruit. Une petite baisse se remarque sur une courbe calme ; sur une courbe qui fluctue beaucoup, elle peut passer inaperçue. Le script place la valeur centrale à zéro et divise chaque écart par le bruit estimé, c'est-à-dire la taille habituelle des fluctuations. Une baisse de `−2` est donc deux fois plus grande que cette fluctuation de référence.
8. Éviter qu'une mesure isolée pèse trop lourd. Un point beaucoup plus bas que tous les autres peut orienter le calcul vers le mauvais creux. Le script limite donc les valeurs à huit fois le bruit dans les deux sens : `−12` devient `−8`, à la même date. Ce choix peut aussi atténuer une vraie baisse très profonde.

Chaque méthode peut lire la courbe d'une étoile avec [`read_prepared_curve`](script/dataset/read_curves.py). Cette fonction renvoie les dates des mesures et le flux préparé à chaque date, sans chercher de transit. Les [deux courbes d'exemple](web/curves.html) sont aussi disponibles en CSV.

Le chemin complet suivi par le programme est donc :

```text
fichiers FITS déjà téléchargés
      ↓ read_kepler_fits_system
filtrage + normalisation de chaque quarter + assemblage
      ↓ preprocess_flux
retrait des variations lentes + écarts rapportés au bruit + limitation des extrêmes
      ↓
courbe préparée dans un csv par étoile : dates et flux, que les méthodes peuvent lire
```


## 4. Comprendre le BLS avec MyBLS, puis Astropy

### 4.1 Idée intuitive

MyBLS est le BLS pédagogique écrit dans `script/bls/mybls/`. Il reçoit uniquement les dates et le flux préparé décrits à la section 3. Il cherche un motif qui ressemble à une boîte :

```text
flux normal ─────────┐       ┌─────────
                    │       │
flux en transit     └───────┘
```

Le modèle est volontairement simple. Un vrai transit possède des bords arrondis et dépend de l'assombrissement centre-bord de l'étoile, mais une boîte donne une approximation rapide de trois propriétés : sa position, sa durée et sa profondeur.

### 4.2 Pourquoi ne voit-on pas directement les transits ?

Une période de 10 jours observée pendant 270 jours produit environ 27 transits. Chaque transit peut ne durer que quelques heures. Sur le graphique complet, ces petites baisses sont noyées parmi des milliers de points.

L'idée est donc de tester une période `P`, puis de superposer mentalement tous les intervalles de longueur `P`. Si `P` est correcte, les transits se placent les uns au-dessus des autres. Si `P` est incorrecte, les baisses se répartissent à des phases différentes et ne forment pas de motif stable.

### 4.3 Calcul de la phase

Pour une période d'essai `P` et une origine `t₀`, on transforme chaque date en phase :

```text
φᵢ = partie fractionnaire de ((tᵢ - t₀) / P)
```

La phase est comprise entre 0 et 1 :

- `φ = 0` : début d'un cycle ;
- `φ = 0,5` : milieu du cycle ;
- `φ` proche de 1 : fin du cycle.

Deux mesures séparées exactement de `P` jours ont la même phase. Replier la courbe revient à tracer `yᵢ` en fonction de `φᵢ` plutôt qu'en fonction de la date absolue.

### 4.4 Ajustement de la boîte

Pour chaque période, le BLS essaie également plusieurs durées et plusieurs positions de la boîte. Le modèle possède deux niveaux :

```text
mᵢ = niveau normal             hors de la boîte
mᵢ = niveau normal - profondeur dans la boîte
```

`fit_box` dans `box.py` sépare les mesures placées dans la boîte de celles placées hors de la boîte. Il calcule la moyenne de chaque groupe. La profondeur est la différence entre le niveau extérieur et le niveau intérieur. Si cette différence est négative, le signal est une hausse de lumière et la boîte est rejetée.

Il choisit les paramètres qui réduisent le plus les résidus :

```text
RSS = Σ (yᵢ - mᵢ)²
```

Autrement dit, il compare la courbe à une ligne presque constante puis demande : « une petite boîte négative répétée améliore-t-elle nettement l'explication des données ? »

Le calcul est répété pour un grand nombre de périodes. La période donnant le meilleur signal devient le candidat principal du système.

### 4.5 Où se trouve le code ?

Le code est séparé selon son rôle :

```text
script/bls/
├── mybls/           implémentation pédagogique écrite dans ce projet
└── astropy/          appel à la bibliothèque scientifique Astropy
```

La section 3 décrit la préparation dans `script/dataset/`. Les sections 4.3 à 4.9 expliquent les fonctions de `mybls/`. Astropy est expliqué ensuite, après que le calcul simple a été entièrement déroulé.

### 4.6 Construire la liste des périodes

MyBLS ne connaît pas la période de la planète. `period_grid(minimum, maximum, count)` dans `script/bls/mybls/search.py` construit une liste régulièrement espacée. L'évaluation réelle appelle :

```python
periods = period_grid(0.5, 30.0, 300)
```

Le pas vaut :

```text
(30,0 - 0,5) / (300 - 1) = 0,0987 jour
```

La liste commence donc approximativement par `0,5000`, `0,5987`, `0,6973` et se termine par `30,0000` jours. Ces valeurs sont générées en mémoire. Elles ne viennent ni du catalogue ni de la période connue de la planète.

Pour chacune des 300 périodes, MyBLS essaie :

1. les durées `0,08`, `0,20` et `0,50` jour ;
2. 100 positions possibles de la boîte dans le cycle ;
3. tous les couples période, durée et position ainsi formés.

### 4.7 Organiser tous les essais

`box_least_squares` dans `search.py` organise les essais ainsi :

```text
pour chaque période
    pour chaque durée
        pour chacune des 100 positions
            ajuster la boîte
            mesurer son erreur
```

### 4.8 Garder la meilleure boîte

La puissance MyBLS est :

```text
puissance = erreur du modèle constant - erreur du modèle avec boîte
```

La boîte qui maximise cette réduction d'erreur devient le résultat MyBLS. Une grande puissance signifie que les deux niveaux de la boîte expliquent mieux la courbe qu'une luminosité constante.

### 4.9 Lire le résultat MyBLS

| Champ | Signification |
|---|---|
| `period` | période du meilleur motif |
| `duration` | durée de la boîte |
| `transit_time` | position temporelle du transit dans le cycle |
| `depth` | différence entre le niveau extérieur et le niveau intérieur |
| `power` | erreur retirée grâce à la boîte |
| `inside_level` | flux moyen dans la boîte |
| `outside_level` | flux moyen hors de la boîte |
| `points_inside` | nombre de mesures dans la boîte |

Trouver une boîte ne suffit pas pour déclarer une exoplanète : même une étoile sans planète possède toujours un meilleur essai parmi tous ceux testés.

Les fichiers MyBLS suivent exactement ces étapes :

| Fichier | Rôle |
|---|---|
| `observations.py` | vérifie les mesures, les trie et fait commencer le temps à zéro |
| `phase.py` | replie les dates pour une période |
| `box.py` | ajuste une boîte et calcule son erreur |
| `search.py` | construit les périodes, organise les essais et renvoie le meilleur résultat |
| `script/evaluate_mybls.py` | charge les courbes, calcule les scores et applique le seuil |

### 4.10 Exemple minimal complet

Cet exemple fabrique une baisse de `2 %`, longue de `0,16` jour et répétée tous les deux jours :

```python
from script.bls.mybls.search import box_least_squares, period_grid

times = [index * 0.02 for index in range(1000)]
flux = [
    0.98 if time % 2.0 < 0.16 else 1.0
    for time in times
]

result = box_least_squares(
    times,
    flux,
    periods=period_grid(1.5, 2.5, 101),
    durations=[0.16],
    phase_steps=100,
)

print(result.period)
print(result.duration)
print(result.depth)
```

Le résultat attendu est une période proche de `2` jours, une durée proche de `0,16` jour et une profondeur proche de `0,02`.

### 4.11 Domaine exploré par Astropy

L'implémentation sépare la recherche en trois bandes :

| Périodes testées | Durées de boîte testées en jours | Équivalent en heures |
|---|---|---|
| 0,5 à 1 jour | 0,02 ; 0,04 ; 0,06 | 0,48 ; 0,96 ; 1,44 h |
| 1 à 3 jours | 0,04 ; 0,08 ; 0,125 ; 0,20 | 0,96 ; 1,92 ; 3 ; 4,8 h |
| 3 à 30 jours | 0,08 ; 0,125 ; 0,20 ; 0,30 ; 0,50 | 1,92 ; 3 ; 4,8 ; 7,2 ; 12 h |

Au total, environ 100 000 périodes sont distribuées uniformément en fréquence `1/P`. Une grille régulière en fréquence contrôle mieux le décalage de phase accumulé sur une longue observation qu'une grille simplement régulière en période.

Une étude de convergence a vérifié la densité de la grille sur les 32 positifs d'entraînement :

| Taille de grille | Périodes connues retrouvées |
|---:|---:|
| 50 000 | 22/32 |
| 100 000 | 23/32 |
| 200 000 | 23/32 |

Passer de 100 000 à 200 000 ne retrouve aucun système supplémentaire dans ce test. La grille de 100 000 est donc conservée pour réduire le temps de calcul.

### 4.12 Pourquoi utiliser Astropy ?

Le calcul est réalisé par [`astropy.timeseries.BoxLeastSquares`](https://docs.astropy.org/en/stable/timeseries/bls.html), avec :

```python
BoxLeastSquares(...).power(
    period_grid,
    durations,
    objective="snr",
    method="fast",
    oversample=10,
)
```

Astropy est une bibliothèque scientifique communautaire de référence en astronomie. Le projet ne compare donc pas le futur réseau à une réécriture approximative du BLS, mais à l'implémentation maintenue par Astropy.

Références :

- Kovács, Zucker et Mazeh (2002), [*A box-fitting algorithm in the search for periodic transits*](https://doi.org/10.1051/0004-6361:20020802) ;
- Astropy Collaboration (2022), [présentation d'Astropy v5](https://doi.org/10.3847/1538-4357/ac7c74).

La dépendance est bornée dans `requirements.txt` à `astropy>=8,<9`.

### 4.13 Ce que renvoie Astropy pour un système

Pour le meilleur motif trouvé, le programme enregistre notamment :

| Résultat | Interprétation |
|---|---|
| `period_days` | période estimée |
| `duration_days` | durée estimée de la boîte |
| `transit_epoch_days` | position temporelle estimée du transit |
| `depth` | profondeur de la boîte dans le flux normalisé |
| `depth_snr` | rapport signal sur bruit de la profondeur |
| `log_likelihood` | qualité d'ajustement statistique |
| `observed_transits` | nombre de passages couverts par les observations |

Le BLS trouve toujours son meilleur motif, même sur une étoile sans planète. Il faut donc encore décider si ce meilleur motif est suffisamment crédible.

---

## 5. Du meilleur motif à une décision binaire

### 5.1 Pourquoi la puissance BLS seule ne suffit pas

MyBLS et Astropy trouvent toujours leur meilleur motif, y compris dans une courbe sans planète. Une étoile variable, une binaire à éclipses ou une discontinuité instrumentale peut ressembler à une boîte. Il faut donc transformer le résultat de chaque méthode en score, puis définir à partir de quel score la réponse devient positive.

### 5.2 Score et seuil de MyBLS

MyBLS transforme sa puissance en score relatif :

```text
score = puissance de la meilleure boîte / erreur du modèle constant
```

L'erreur du modèle constant est calculée avant toute boîte :

```text
erreur du modèle constant = somme((fluxᵢ - moyenne du flux)²)
```

Le score représente donc la part de cette erreur que la meilleure boîte parvient à retirer.

MyBLS n'est pas entraîné : il ne modifie aucun poids et n'apprend aucun modèle. Seul son seuil de décision est calibré.

Les données de calibration se trouvent dans le dataset général :

- `data/kepler_3000/manifest.csv` fournit les identifiants et les labels ;
- `data/kepler_3000/fits/<kepid>/` contient les courbes ;
- `script/evaluate_mybls.py` prend les 5 premières étoiles `CONFIRMED` et les 45 premières étoiles `CONTROL` dont le `split` vaut `train`.

Le label `CONFIRMED` vient du catalogue Kepler. Le label `CONTROL` désigne une étoile témoin (section 2.2). `script/calibrate.py` essaie les seuils possibles sur ces 50 scores et retient celui qui maximise F1. Ce seuil est ensuite appliqué sans modification à 5 autres étoiles `CONFIRMED` et 45 autres étoiles `CONTROL` du groupe `validation`.

La décision MyBLS est alors :

```text
score ≥ seuil : positif
score < seuil : négatif
```

### 5.3 Score de contrôle utilisé par Astropy

Astropy calcule avec `compute_stats` des informations absentes de MyBLS. Le projet compare notamment le modèle en boîte à un modèle harmonique, plus adapté à une variation lisse.

On note :

- `ΔlogL_harmonique` la statistique Astropy comparant le modèle harmonique au modèle en boîte ;
- `D/P` la fraction de l'orbite occupée par le transit.

Le score retenu est :

```text
S = √[ max(0, -ΔlogL_harmonique) / (D/P) ]
```

Dans la convention renvoyée ici par Astropy, une valeur négative de `ΔlogL_harmonique` favorise la boîte. Le signe moins transforme cet avantage en quantité positive. La division par `D/P` privilégie les baisses courtes par rapport à la période, forme attendue pour un transit planétaire plutôt que pour une variation occupant une grande partie du cycle.

Ce score de contrôle est construit autour des statistiques du BLS Astropy ; ce n'est pas une constante officielle valable pour toute étude.

### 5.4 Choix du seuil Astropy

Une décision nécessite un seuil `T` :

```text
si S ≥ T : système déclaré détecté
si S < T : système déclaré non détecté
```

Un seuil faible retrouve davantage de planètes mais accepte davantage de faux positifs. Un seuil élevé réduit les fausses alertes mais manque des planètes.

Le seuil opérationnel est `162,8`, arrondi depuis `162,771681…`. Il maximise le score F1 sur les données de développement dans la plupart des plis.

### 5.5 Validation croisée Astropy à six plis, étape par étape

Même si le BLS n'apprend pas des millions de poids, choisir son score et son seuil à partir des labels est déjà une forme d'ajustement. Pour ne pas mesurer le résultat sur les mêmes objets qui ont choisi le seuil :

1. les 42 positifs et les 2 958 contrôles sont répartis de manière stratifiée en six plis ;
2. chaque pli contient 500 systèmes, dont 7 positifs ;
3. on met un pli de côté ;
4. sur les 2 500 autres systèmes, on compare quatre scores de contrôle et on choisit le seuil maximisant F1 ;
5. on applique ce choix aux 500 systèmes laissés de côté ;
6. on recommence jusqu'à ce que chaque système ait été laissé de côté une fois ;
7. on réunit les 3 000 décisions qui ont toutes été produites hors de leur ensemble de calibration.

Le score `short_box_vs_harmonic`, c'est-à-dire la formule ci-dessus, a été choisi dans les six plis. Cinq plis ont choisi un seuil proche de 162,77 et un pli un seuil proche de 172,77.

---

## 6. Comment lire les résultats ?

### 6.1 Les quatre cas possibles

| Vérité du catalogue | Décision BLS | Nom |
|---|---|---|
| confirmé | détecté | vrai positif (`TP`) |
| contrôle | détecté | faux positif (`FP`) |
| confirmé | non détecté | faux négatif (`FN`) |
| contrôle | non détecté | vrai négatif (`TN`) |

Résultat hors pli :

|  | 42 confirmés | 2 958 contrôles |
|---|---:|---:|
| BLS détecté | 11 vrais positifs | 14 faux positifs |
| BLS non détecté | 31 faux négatifs | 2 944 vrais négatifs |

### 6.2 Précision

La précision répond à la question :

> Parmi les systèmes signalés par le BLS, combien sont réellement confirmés dans le catalogue ?

```text
précision = TP / (TP + FP)
          = 11 / (11 + 14)
          = 11 / 25
          = 44,0 %
```

Le BLS émet 25 alertes ; 11 correspondent à un système confirmé et 14 à un contrôle.

### 6.3 Rappel

Le rappel répond à une autre question :

> Parmi tous les systèmes confirmés du dataset, combien sont retrouvés ?

```text
rappel = TP / (TP + FN)
       = 11 / (11 + 31)
       = 11 / 42
       = 26,2 %
```

Le seuil est donc conservateur : il évite beaucoup de fausses alertes mais ne retient qu'environ un quart des systèmes confirmés.

### 6.4 F1

Le score F1 est la moyenne harmonique de la précision et du rappel :

```text
F1 = 2 × précision × rappel / (précision + rappel)
   = 32,8 %
```

Il devient faible si l'une des deux grandeurs est faible. Il permet de rechercher un compromis, mais il ne remplace pas l'examen séparé de la précision et du rappel.

### 6.5 Pourquoi l'accuracy serait trompeuse

L'exactitude globale vaudrait :

```text
accuracy = (TP + TN) / 3 000
         = (11 + 2 944) / 3 000
         = 98,5 %
```

Ce nombre semble excellent. Pourtant, une méthode répondant toujours « aucun système détecté » aurait :

```text
2 958 / 3 000 = 98,6 %
```

Elle aurait une meilleure accuracy tout en ne trouvant aucune planète. C'est pourquoi l'accuracy n'est pas la métrique principale sur ce dataset déséquilibré.

### 6.6 Période retrouvée et classification ne sont pas identiques

Pour vérifier la période, une estimation est considérée correcte si elle est à 1 % près :

- de la période cataloguée ;
- de sa moitié ;
- ou de son double.

Les facteurs 1/2 et 2 sont acceptés parce qu'un périodogramme peut confondre une période avec une harmonique.

Le BLS retrouve ainsi une période compatible pour 29 des 42 systèmes positifs. Mais seulement 11 franchissent le seuil de classification. Parmi ces 11 alertes positives correctes, 10 possèdent une période compatible.

Cela montre les deux étapes distinctes :

1. trouver un pic à une période intéressante ;
2. décider que ce pic est assez crédible pour déclencher une alerte.

### 6.7 Interprétation honnête

Le résultat ne signifie ni « BLS marche à 44 % », ni « BLS ne vaut rien ».

- La précision de 44 % signifie que 11 des 25 alertes sont confirmées.
- Le rappel de 26,2 % signifie que 31 des 42 systèmes confirmés sont manqués au seuil retenu.
- Le taux de faux positifs parmi les contrôles est seulement `14/2 958 ≈ 0,47 %`.
- Mais, puisque les positifs sont très rares, ces 14 erreurs suffisent à dépasser les 11 bonnes alertes.

Le futur réseau devra donc améliorer le compromis : retrouver plus de systèmes confirmés sans laisser exploser les fausses alertes.

---

## 7. Comment comparer correctement le futur réseau de neurones ?

La comparaison devra respecter au minimum les règles suivantes :

1. entraîner le réseau uniquement avec `kepler_training` ;
2. choisir son architecture et ses paramètres avec la partition `validation` de ce dataset ;
3. ne jamais utiliser les 3 000 KIC de `kepler_3000` pendant ces deux étapes ;
4. appliquer ensuite le BLS et le réseau aux mêmes 3 000 systèmes de comparaison ;
5. pour chaque étoile, fournir aux deux méthodes les mêmes mesures de temps et de flux, issues des mêmes fichiers FITS ;
6. publier la matrice de confusion, la précision, le rappel et F1 ;
7. comparer aussi les courbes précision-rappel pour ne pas dépendre d'un seul seuil ;
8. mesurer le temps de calcul et, pour le réseau, le coût de l'entraînement ;
9. documenter toute représentation imposée au réseau : taille fixe, interpolation, fenêtres ou repliement.

Le réseau pourrait être meilleur parce qu'il peut apprendre des formes plus complexes qu'une boîte : bords arrondis, bruit corrélé, variabilité stellaire ou artefacts caractéristiques. Mais cette conclusion ne sera valable que si aucune information du catalogue n'entre accidentellement dans ses données d'entrée.

---

## 8. Reproduire l'expérience

### 8.1 Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 8.2 Construire ou reprendre le dataset

Pour repartir de zéro, lancer `./dataset.sh` depuis la racine. Le script efface d'abord les anciens FITS et leurs états de téléchargement, puis recrée les manifestes et télécharge les deux jeux.

```bash
./python.sh -m script.dataset.build_benchmark
./python.sh -m script.dataset.download_fits --profile benchmark
```

Le téléchargement est reprenable. Les fichiers déjà validés ne sont pas téléchargés une seconde fois. L'état est conservé dans `data/kepler_3000/download_status.csv`.

Les scores de la section 6 ont été obtenus sur les jeux déjà téléchargés. Après reconstruction avec trois quarters consécutifs, il faut refaire la calibration et l'évaluation.

Pour construire le dataset équilibré destiné à l'entraînement du réseau :

```bash
./data_training.sh
```

La commande crée d'abord le manifeste, puis télécharge les courbes dans `data/kepler_training/`. Elle peut être relancée après une interruption : les systèmes déjà terminés sont ignorés. Une barre de progression affiche en continu le nombre de systèmes complets, partiels et absents.

Deux commandes partielles sont également disponibles :

```bash
./data_training.sh manifest
./data_training.sh download
```

Le nombre de téléchargements simultanés vaut 4 par défaut et peut être modifié ainsi :

```bash
DATA_WORKERS=8 ./data_training.sh
```

### 8.3 Calibrer et évaluer MyBLS

```bash
./python.sh -m script.evaluate_mybls --split train \
  --output data/bls-mybls-calibration.json
./python.sh -m script.calibrate data/bls-mybls-calibration.json
./python.sh -m script.evaluate_mybls --split validation \
  --threshold SEUIL --output data/bls-mybls-validation-sample.json
```

La deuxième commande affiche la valeur `threshold` à utiliser à la place de `SEUIL` dans la troisième.

### 8.4 Calculer les scores Astropy

```bash
./python.sh -m script.evaluate_fits --split train --engine official \
  --threshold 162.8 --output data/bls-official-train.json
./python.sh -m script.evaluate_fits --split validation --engine official \
  --threshold 162.8 --output data/bls-official-validation.json
./python.sh -m script.evaluate_fits --split test --engine official \
  --threshold 162.8 --output data/bls-official-test.json
```

### 8.5 Refaire la validation croisée et le dashboard

```bash
./python.sh -m script.cross_validate_official_bls
./python.sh script/export_official_dashboard.py
```

### 8.6 Régénérer la figure d'exemple

```bash
./python.sh -m script.plot_system_example
```

### 8.7 Lancer le dashboard localement

```bash
./python.sh web/server.py
```

Puis ouvrir <http://localhost:8000>. La version publique est déployée automatiquement sur [GitHub Pages](https://tcrouzet.github.io/EmileTipe/) lorsque `web/` change sur `main`.

### 8.8 Exécuter les tests

```bash
./python.sh -m unittest discover -s tests -v
```

---

## 9. Fichiers importants

```text
data/kepler_3000/
  manifest.csv                 un système et son label par ligne
  download_status.csv         état reprenable des téléchargements
  fits/<KIC>/*.fits            observations, non publiées dans Git
data/kepler_training/
  manifest.csv                 1 500 confirmés et 1 500 contrôles
  download_status.csv         état reprenable des téléchargements
  fits/<KIC>/*.fits            observations, non publiées dans Git

script/
  config.py                    paramètres communs
  dataset/build_benchmark.py   manifeste du jeu de comparaison
  dataset/build_training.py    manifeste du jeu d'entraînement
  dataset/read_curves.py       lecture des courbes Kepler
  dataset/preprocessing.py    nettoyage et normalisation du flux
  bls/mybls/                   implémentation pédagogique du projet
  bls/astropy/                 appel à la bibliothèque Astropy
  evaluate_fits.py             calcul des scores sur les systèmes
  cross_validate_official_bls.py
                               choix hors pli du score et du seuil
  export_official_dashboard.py création de web/results.json
  plot_system_example.py       figure scientifique du README

web/                           dashboard statique
tests/                         tests automatisés
slides/                        présentation générale
```

## Glossaire minimal

| Terme | Définition courte |
|---|---|
| BLS | recherche d'une baisse rectangulaire et périodique dans une série temporelle |
| cadence | intervalle entre deux mesures successives |
| courbe de lumière | flux d'une étoile représenté en fonction du temps |
| FITS | format de fichier scientifique utilisé en astronomie |
| flux | quantité de lumière mesurée par unité de temps |
| KIC | identifiant d'une étoile dans le Kepler Input Catalog |
| KOI | objet Kepler sélectionné pour une analyse approfondie |
| quarter | segment d'environ trois mois de la mission Kepler |
| transit | passage d'une planète devant son étoile, produisant une baisse de flux |
| TCE | signal périodique ayant franchi le seuil automatique du pipeline Kepler |

## Limites actuelles à garder en tête

- Une étoile témoin peut héberger une planète que Kepler n'a pas détectée.
- Les trois quarters sont consécutifs, mais le premier peut varier selon l'étoile. Des interruptions peuvent aussi subsister à l'intérieur d'un quarter.
- Les incertitudes de flux ne sont pas utilisées par le BLS actuel.
- Le filtre médian et l'écrêtage peuvent modifier certains signaux.
- La plage 0,5–30 jours exclut les périodes plus longues.
- Le score de contrôle et le seuil sont propres à ce protocole.

Ces limites devront être conservées ou explicitement prises en compte lors de la comparaison avec le réseau de neurones.
