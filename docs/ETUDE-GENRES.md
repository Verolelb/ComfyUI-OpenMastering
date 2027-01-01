# Étude des genres — profils de mastering OpenMastering

Ce document explique comment les **126 profils de genre** (`GENRE_TARGETS`,
`om_engine.py`) et les presets par module ont été construits, ce qui est
mesuré et ce qui est « voisé » (choix d'ingénieur), et quelles sont les
limites.

## 1. Objectif

Un profil de genre décrit quatre choses, utilisées par l'assistant
`Open Mastering Auto (AI)` :

| Champ | Unité | Rôle |
|---|---|---|
| `lufs` | LUFS (ITU-R BS.1770-4) | loudness intégrée visée pour le master |
| `dynamic_range` | LU (loudness range, fenêtres 3 s) | dynamique visée ; l'assistant ne compresse que si le mix est **plus** dynamique que la cible |
| `bands` | dB relatifs à la bande 1 kHz | équilibre tonal par bande d'octave : 31,5 · 63 · 125 · 250 · 500 · 1k · 2k · 4k · 8k · 16k Hz ; l'assistant applique l'écart cible − source (limité à ±5 dB × intensité) |
| `width` | ratio RMS side/mid | largeur stéréo ; l'assistant ajuste le gain side dans [×0,5 ; ×1,8] |

## 2. Sources

- **Loudness** : analyse publiée de **314 876 morceaux commerciaux**
  (Freshly Baked Studios, « Average LUFS by genre ») donnant la médiane et
  l'intervalle interquartile par catégorie ; analyse complémentaire sur
  144 445 titres. Les catégories disponibles sont larges (Metal, Rock, Pop,
  Dance/EDM, House, Electronic, Latin, Afrobeats, Indie, R&B/Soul,
  Country/Folk, Hip-Hop/Rap, Gospel, Reggae/Dancehall, Singer-songwriter,
  Jazz, Ambient).
  https://freshlybakedstudios.com/blog/average-lufs-by-genre
- **Étude AES (2024)** « Exploring… MixCheck Studio » (AES Convention Paper
  10186) : analyse de loudness, profil tonal, compatibilité mono, clipping et
  phase sur 30 genres déclarés par les utilisateurs — pas de table chiffrée
  exploitable par genre.
  https://joshreiss.github.io/documents/2024/Mourgela2024Exploring.pdf
- **Étude ISMIR 2015** sur l'évolution des dynamiques : la dynamique dépend
  davantage de l'année de sortie que du genre ; les médianes historiques ne
  sont pas des propriétés intrinsèques d'un style.
  https://archives.ismir.net/ismir2015/paper/000136.pdf
- **Spotify** : normalisation de lecture à −14 LUFS (niveau d'écoute, pas une
  cible de master).
  https://artists.spotify.com/help/article/loudness-normalization

### Ce qui n'existe pas publiquement

Aucune table publique vérifiable ne donne, genre par genre, la **LRA**, le
**crest factor**, la **balance tonale par octave** ou le **rapport side/mid**
d'un master. Ces champs sont donc des valeurs de **voicing** (pratique de
mastering + instrumentation du style), pas des mesures. Elles sont
volontairement modérées : aucun profil n'impose +12 dB dans une bande.

## 3. Méthode

1. **Ancrage loudness** : quand la catégorie mesurée correspond au style, la
   médiane publiée est reprise comme base (Pop −9,5 ; Rock −9,2 ; Metal −8,4 ;
   Punk/Emo −8,5 ; Dance/EDM −8,7 ; House −9,1 ; Alternative −9,2 ; Electro
   −9,0 ; Latin Pop −9,2… ; R&B/Soul −9,6 ; Country −9,6 ; Hip-Hop −9,7 ;
   Gospel −9,9 ; Reggae −10,1 ; Singer-songwriter −10,6 ; Jazz −12,8 ;
   Ambient −14,8).
2. **Modération streaming** : les médianes mesurées sont des masters
   « loudness war » (souvent écoutés après normalisation à −14 LUFS). Les
   sous-genres sont décalés de ±0,3 à ±1,5 dB selon leur dynamique propre
   (ex. Death Metal −7,8 ; Hardcore/Gabber −7,5 ; Pop Ballad −11,5 ;
   Classical −18 ; Audiobook −18 ; ASMR −22).
3. **Dynamique** : LRA d'autant plus élevée que le style est acoustique ou
   large (Classical 13 LU, Orchestral 12, Ambient 9, Trap 4, Metal 3,5-4,5).
4. **Équilibre tonal** : curves construites par famille :
   - électronique/dance : sub et basse forts (+7…+10 dB à 63 Hz), médiums
     creusés, aigus contrôlés ;
   - metal : low-mid creusés (scoop), présence 2-4 kHz selon sous-genre,
     black metal froid et fin (−3 dB sous 100 Hz, −11 dB à 16 kHz) ;
   - hip-hop : sub +9…+10 dB à 63-125 Hz, aigus prudents ;
   - acoustique/classique/jazz : pente douce, peu de sub, aigus naturels ;
   - lo-fi/vaporwave : bande passante réduite (chute dès 4-8 kHz) ;
   - parole : coupure sous 80-100 Hz, présence 250 Hz-3 kHz, chute au-delà.
5. **Largeur** : 0,05-0,10 pour la voix seule, 0,35-0,45 pour l'acoustique et
   le hip-hop, 0,50-0,58 pour pop/rock, 0,60-0,70 pour ambient, trance,
   shoegaze, hyperpop, trailer.

Les 9 profils d'origine (Universal, Pop, EDM, Hip-Hop, Rock, Acoustic/Folk,
Jazz/Classical, Lo-Fi, Podcast) sont conservés avec leurs bandes ; leurs
cibles de loudness ont été alignées sur les médianes publiées (Pop −9,5,
Rock −9,2, Hip-Hop −9,7, Jazz/Classical −18, Lo-Fi −12,5, etc.).

## 4. Limites

- Les valeurs de loudness sont **descriptives** (médianes de titres
  commercialisés), pas prescriptives. Un master à −14 LUFS reste valable, et
  le réglage `target_lufs` du node permet de forcer n'importe quelle valeur
  (−30…−5) au lieu de la loudness du genre (0 = loudness du genre).
- Les champs tonaux, largeur et dynamique sont des voicings raisonnés : un
  morceau de référence (entrée `reference`) donne une cible mesurée plus
  fiable pour un projet précis.
- Les sous-genres ne sont pas des mesures publiées séparément ; ils sont
  extrapolés par famille, comme indiqué ci-dessus.

## 5. Presets par module

En plus des profils de genre, chaque module a des presets voisés :

- **EQ** : Flat, De-Rumble, De-Mud, Warm, Airy, Club, Vocal Clarity, Smile,
  Pop Polish, Trap Sub, Boom Bap Warm, EDM Club, Trance Air, Rock Classic,
  Metal Scoop, Death Metal Grind, Black Metal Cold, Djent Tight, Doom Heavy,
  Acoustic Natural, Lo-Fi Tape, Jazz Smooth, Classical Open, Cinematic Wide,
  Reggae Roots, Vocal Bright, Broadcast Voice, Bass Boost, Sub Cut.
- **Dynamics** : Off, Gentle Glue, Punchy, Broadcast, Pop Glue, Rock Glue,
  EDM Pump, Trap Punch, Metal Tight, Drum Bus, Parallel Smash, Vocal Level,
  Podcast Level, Classical Gentle, Ambient Slow.
- **Limiter** : Limit -1 dBTP, Safe -2 dBTP, Push +3/+6/+9 dB, CD -0.3 dBTP,
  Transparent -1 dBTP, Streaming -1 dBTP, Fast EDM, Rock Punch, Slow
  Classical, Vinyl Safety -3 dBTP.
- **Imager** : Natural, Narrow, Wide, Wide + Mono Bass, Mono, Bass Mono
  100 Hz, Club Wide, Vocal Focus, Retro Narrow, Ambient Ultra Wide, Ear Wide,
  Mono Bass 150 Hz.
- **Exciter** : Off, Subtle Air, Bright, Warm Tape, Metal Grit, Vocal Presence,
  Lo-Fi Crush, Cinematic Shimmer, 808 Bite, Pop Sparkle.

## 6. Tableaux des profils (générés depuis `om_engine.GENRE_TARGETS`)

Bandes en dB relatifs à 1 kHz (31,5 · 63 · 125 · 250 · 500 · 1k · 2k · 4k · 8k · 16k).


### Core (1)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Universal / Balanced | -14.0 | 6.0 | 0.45 | `+4.0 +7.0 +6.0 +4.0 +2.0 +0.0 -1.0 -3.0 -4.0 -6.0` |


### Pop (13)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Pop | -9.5 | 5.0 | 0.50 | `+6.0 +8.0 +7.0 +4.0 +1.0 +0.0 -1.5 -3.5 -4.0 -5.5` |
| Pop Ballad | -11.5 | 7.0 | 0.45 | `+4.0 +6.0 +5.0 +3.0 +1.0 +0.0 -1.5 -3.0 -4.5 -6.5` |
| Dance-Pop | -9.0 | 4.5 | 0.55 | `+7.0 +9.0 +7.0 +3.5 +1.0 +0.0 -1.0 -3.2 -4.0 -5.0` |
| Synth-Pop | -9.5 | 5.0 | 0.58 | `+6.0 +8.0 +7.0 +4.0 +1.5 +0.0 -1.5 -3.5 -4.0 -5.5` |
| K-Pop | -8.8 | 4.5 | 0.56 | `+7.0 +9.0 +7.0 +3.5 +1.0 +0.0 -1.2 -3.2 -3.8 -5.0` |
| J-Pop / Anime Pop | -9.0 | 4.5 | 0.52 | `+6.0 +8.0 +7.0 +3.5 +1.0 +0.0 -1.3 -3.3 -4.0 -5.5` |
| Hyperpop | -8.5 | 3.5 | 0.70 | `+7.0 +9.0 +6.0 +2.0 +0.5 +0.0 -1.0 -2.5 -3.0 -4.0` |
| Latin Pop | -9.2 | 5.0 | 0.48 | `+6.0 +8.0 +7.0 +4.0 +1.5 +0.0 -1.5 -3.5 -4.5 -6.0` |
| Reggaeton | -9.0 | 5.0 | 0.48 | `+7.0 +9.5 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -5.0 -7.0` |
| Afrobeats | -9.4 | 5.0 | 0.50 | `+7.0 +9.5 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -4.5 -6.5` |
| Bollywood / Indian Pop | -9.5 | 5.0 | 0.50 | `+6.0 +8.0 +7.0 +4.0 +1.0 +0.0 -1.5 -3.0 -4.0 -5.5` |
| Arabic Pop | -9.8 | 5.5 | 0.48 | `+6.0 +8.5 +7.5 +4.5 +1.5 +0.0 -1.5 -3.5 -4.5 -6.0` |
| Chanson / Variete | -12.0 | 7.5 | 0.42 | `+3.0 +5.0 +4.0 +3.0 +2.0 +0.0 -1.5 -3.5 -5.0 -7.0` |


### Rock (13)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Rock | -9.2 | 6.0 | 0.55 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -2.0 -3.5 -5.0 -8.0` |
| Classic Rock | -10.5 | 7.0 | 0.52 | `+4.0 +6.0 +5.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Hard Rock | -8.9 | 5.5 | 0.54 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Indie Rock | -9.6 | 6.5 | 0.52 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Alternative | -9.2 | 5.5 | 0.55 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.5 -4.5 -7.0` |
| Punk / Pop-Punk | -8.5 | 4.5 | 0.52 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.0 -6.5` |
| Emo / Post-Hardcore | -8.5 | 4.5 | 0.55 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Garage Rock | -9.5 | 6.0 | 0.48 | `+3.0 +5.0 +5.0 +4.0 +2.5 +0.0 -2.0 -3.5 -6.0 -9.0` |
| Blues Rock | -10.0 | 7.0 | 0.48 | `+3.0 +5.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Psychedelic / Prog Rock | -10.0 | 7.5 | 0.60 | `+4.0 +6.0 +5.0 +3.5 +1.5 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Post-Rock | -11.5 | 10.0 | 0.58 | `+4.0 +6.0 +5.0 +3.0 +1.5 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Shoegaze / Dream Pop | -10.0 | 6.5 | 0.68 | `+4.0 +6.0 +4.0 +2.0 +1.0 +0.0 -2.0 -4.0 -5.5 -8.0` |
| Surf Rock | -11.0 | 7.0 | 0.45 | `+2.0 +4.0 +4.0 +3.5 +2.5 +0.0 -2.0 -3.5 -6.0 -9.0` |


### Metal (10)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Metal | -8.4 | 4.5 | 0.52 | `+5.0 +7.0 +6.0 +4.0 +1.0 +0.0 -2.0 -3.5 -5.0 -7.5` |
| Heavy Metal | -8.4 | 4.5 | 0.50 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.5 -6.5` |
| Thrash Metal | -8.0 | 4.0 | 0.48 | `+5.0 +7.0 +6.0 +3.5 +1.0 +0.0 -2.0 -3.5 -4.5 -7.0` |
| Death Metal | -7.8 | 3.5 | 0.45 | `+6.0 +8.0 +6.0 +2.5 +0.0 +0.0 -2.5 -4.0 -5.0 -7.5` |
| Black Metal | -9.0 | 4.5 | 0.50 | `-1.0 +1.0 +2.0 +2.0 +1.0 +0.0 -2.0 -5.0 -7.0 -11.0` |
| Doom / Sludge | -9.0 | 6.0 | 0.45 | `+7.0 +9.0 +8.0 +5.0 +2.0 +0.0 -2.0 -4.5 -6.5 -9.0` |
| Metalcore / Deathcore | -8.0 | 3.5 | 0.48 | `+6.0 +8.0 +6.0 +3.0 +0.5 +0.0 -2.0 -3.5 -4.5 -7.0` |
| Prog Metal / Djent | -8.5 | 4.0 | 0.52 | `+6.0 +8.0 +6.0 +3.0 +1.0 +0.0 -2.0 -2.5 -3.5 -6.5` |
| Nu Metal | -8.6 | 4.5 | 0.48 | `+6.0 +8.0 +6.0 +3.5 +1.0 +0.0 -2.0 -3.5 -5.0 -7.5` |
| Power / Symphonic Metal | -8.6 | 5.0 | 0.58 | `+4.0 +6.0 +5.0 +3.5 +1.5 +0.0 -1.5 -3.0 -4.0 -6.0` |


### Electronic (31)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| EDM | -8.7 | 4.0 | 0.55 | `+8.0 +10.0 +8.0 +4.0 +1.0 +0.0 -1.0 -3.5 -4.0 -5.0` |
| House | -9.1 | 5.0 | 0.58 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -4.5 -6.0` |
| Tech House | -9.0 | 4.5 | 0.55 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.2 -4.0 -5.5` |
| Deep House | -9.5 | 6.0 | 0.55 | `+7.0 +9.0 +8.0 +4.0 +1.5 +0.0 -1.5 -4.0 -5.0 -7.0` |
| Progressive House | -9.0 | 5.5 | 0.62 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.0 -3.5 -4.0 -5.5` |
| Big Room | -8.5 | 3.5 | 0.64 | `+8.0 +10.0 +8.0 +3.5 +0.5 +0.0 -1.0 -3.0 -3.5 -4.5` |
| Trance | -9.0 | 5.0 | 0.64 | `+7.0 +9.0 +7.5 +3.5 +1.0 +0.0 -1.0 -3.0 -3.5 -5.0` |
| Psytrance | -8.5 | 4.0 | 0.62 | `+8.0 +10.0 +8.0 +3.0 +1.0 +0.0 -1.0 -2.5 -3.0 -4.5` |
| Hardstyle | -8.0 | 3.0 | 0.55 | `+8.0 +10.0 +8.0 +3.0 +0.5 +0.0 -1.0 -2.5 -3.5 -5.0` |
| Hardcore / Gabber | -7.5 | 2.5 | 0.48 | `+8.0 +10.0 +7.0 +2.0 +0.0 +0.0 -1.5 -2.5 -4.0 -6.0` |
| Techno | -8.8 | 4.0 | 0.52 | `+8.0 +10.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.0 -4.0 -5.5` |
| Minimal Techno | -9.4 | 5.0 | 0.48 | `+7.0 +9.0 +8.0 +4.5 +2.0 +0.0 -2.0 -3.5 -5.0 -7.0` |
| Acid Techno | -8.8 | 4.0 | 0.50 | `+7.0 +9.0 +7.5 +3.5 +1.0 +0.0 -1.0 -3.0 -4.0 -6.0` |
| Electro | -9.0 | 4.5 | 0.55 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -4.5 -6.0` |
| Drum & Bass | -8.8 | 4.0 | 0.56 | `+8.0 +10.0 +8.5 +4.0 +0.5 +0.0 -1.5 -3.0 -3.5 -5.5` |
| Jungle | -9.2 | 4.5 | 0.52 | `+8.0 +10.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -4.5 -7.0` |
| Dubstep | -8.8 | 3.5 | 0.58 | `+8.0 +10.0 +8.5 +4.0 +0.5 +0.0 -1.5 -3.0 -3.5 -5.5` |
| Riddim | -8.5 | 3.0 | 0.52 | `+8.0 +10.0 +8.5 +3.5 +0.0 +0.0 -2.0 -3.5 -4.0 -6.0` |
| Future Bass | -9.0 | 4.0 | 0.68 | `+7.0 +9.0 +7.0 +3.5 +1.0 +0.0 -1.5 -2.5 -3.0 -4.5` |
| UK Garage / 2-Step | -9.5 | 5.0 | 0.55 | `+7.0 +9.0 +7.5 +4.0 +1.0 +0.0 -1.5 -3.5 -4.5 -6.5` |
| Jersey Club / Footwork | -8.8 | 3.5 | 0.52 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Breakcore | -8.0 | 2.5 | 0.58 | `+6.0 +8.0 +6.0 +3.0 +1.5 +0.0 -1.5 -2.5 -3.5 -5.5` |
| Synthwave / Retrowave | -10.0 | 6.0 | 0.60 | `+5.0 +7.0 +6.0 +3.5 +1.5 +0.0 -1.5 -3.5 -4.5 -6.5` |
| Vaporwave | -11.5 | 7.0 | 0.55 | `+4.0 +6.0 +5.0 +3.5 +2.0 +0.0 -2.0 -4.5 -6.5 -10.0` |
| Lo-Fi | -12.5 | 6.0 | 0.40 | `+5.0 +7.0 +6.0 +4.0 +2.0 +0.0 -2.0 -5.0 -8.0 -14.0` |
| Downtempo / Chillout | -11.5 | 7.0 | 0.55 | `+5.0 +7.0 +6.0 +4.0 +2.0 +0.0 -1.5 -3.5 -5.0 -8.0` |
| Trip-Hop | -10.5 | 6.5 | 0.52 | `+6.0 +8.0 +7.0 +4.5 +1.5 +0.0 -2.0 -4.0 -5.5 -9.0` |
| Ambient | -14.8 | 9.0 | 0.62 | `+2.0 +4.0 +4.0 +3.0 +2.0 +0.0 -2.0 -5.0 -8.0 -12.0` |
| Drone | -16.0 | 10.0 | 0.58 | `+1.0 +3.0 +3.0 +3.0 +2.0 +0.0 -2.0 -5.0 -9.0 -13.0` |
| IDM / Glitch | -11.0 | 7.0 | 0.60 | `+4.0 +6.0 +5.0 +3.0 +1.5 +0.0 -2.0 -4.0 -5.5 -8.0` |
| Chiptune / 8-bit | -10.5 | 6.0 | 0.42 | `+3.0 +5.0 +5.0 +3.0 +2.0 +0.0 -1.5 -4.5 -9.0 -16.0` |


### Hip-Hop / R&B (12)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Hip-Hop | -9.7 | 5.0 | 0.40 | `+8.0 +10.0 +9.0 +5.0 +1.0 +0.0 -2.0 -4.0 -5.5 -8.0` |
| Boom Bap | -10.5 | 6.5 | 0.38 | `+6.0 +8.0 +7.0 +4.5 +1.5 +0.0 -2.0 -4.5 -6.5 -10.0` |
| Trap | -8.8 | 4.0 | 0.50 | `+8.0 +10.0 +9.0 +4.5 +0.5 +0.0 -2.0 -3.5 -4.5 -6.5` |
| Drill | -9.0 | 4.5 | 0.45 | `+8.0 +10.0 +8.5 +4.0 +0.5 +0.0 -2.0 -4.0 -5.0 -7.5` |
| Phonk | -8.5 | 3.5 | 0.45 | `+8.0 +10.0 +9.0 +4.5 +0.5 +0.0 -2.0 -4.0 -5.5 -8.0` |
| Grime | -9.0 | 4.0 | 0.48 | `+7.0 +9.0 +8.0 +4.0 +0.5 +0.0 -1.5 -3.0 -4.0 -6.0` |
| R&B / Soul | -9.6 | 5.5 | 0.48 | `+6.0 +8.0 +7.0 +4.5 +1.5 +0.0 -1.5 -3.5 -4.5 -6.5` |
| Neo-Soul | -10.5 | 6.5 | 0.46 | `+5.0 +7.0 +6.0 +4.5 +2.0 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Funk | -10.0 | 6.0 | 0.48 | `+5.0 +7.0 +6.0 +4.0 +2.0 +0.0 -1.5 -3.5 -4.5 -7.0` |
| Disco | -9.8 | 5.5 | 0.56 | `+6.0 +8.0 +7.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Motown / Vintage Soul | -11.0 | 7.5 | 0.45 | `+3.0 +5.0 +5.0 +4.0 +2.5 +0.0 -2.0 -4.0 -6.0 -10.0` |
| Gospel | -9.9 | 5.5 | 0.50 | `+5.0 +7.0 +6.0 +4.0 +2.0 +0.0 -1.5 -2.5 -3.5 -6.0` |


### Caribbean / Latin / African (11)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Reggae | -10.1 | 6.0 | 0.48 | `+7.0 +9.0 +8.0 +4.5 +1.0 +0.0 -2.0 -4.0 -5.5 -8.0` |
| Dancehall | -9.6 | 5.0 | 0.50 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -2.0 -3.5 -5.0 -7.0` |
| Dub | -10.8 | 7.0 | 0.60 | `+8.0 +10.0 +9.0 +5.0 +1.5 +0.0 -2.0 -4.5 -6.5 -10.0` |
| Ska | -10.0 | 6.0 | 0.48 | `+3.0 +5.0 +5.0 +4.0 +2.5 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Salsa / Afro-Cuban | -10.0 | 6.5 | 0.48 | `+5.0 +7.0 +6.0 +4.0 +2.0 +0.0 -1.5 -3.0 -4.0 -6.5` |
| Cumbia | -10.0 | 6.0 | 0.45 | `+6.0 +8.0 +7.0 +4.0 +2.0 +0.0 -1.5 -3.5 -5.0 -8.0` |
| Bachata / Merengue | -9.8 | 5.5 | 0.45 | `+6.0 +8.0 +7.0 +4.0 +1.5 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Zouk / Kompa | -9.5 | 5.5 | 0.48 | `+6.0 +8.0 +7.0 +4.0 +1.5 +0.0 -1.5 -3.5 -4.5 -6.5` |
| Amapiano | -9.3 | 5.5 | 0.50 | `+7.0 +9.0 +8.0 +4.0 +1.5 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Kuduro / Coupe-Decale | -9.3 | 4.5 | 0.48 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Highlife / Classic Afrobeat | -10.5 | 6.5 | 0.50 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |


### Acoustic / Roots (8)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Acoustic / Folk | -11.5 | 8.0 | 0.35 | `+0.0 +2.0 +3.0 +3.0 +2.0 +0.0 -1.5 -3.0 -5.0 -8.0` |
| Singer-Songwriter | -10.6 | 7.5 | 0.38 | `+1.0 +3.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Country | -9.6 | 6.0 | 0.48 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.0 -4.0 -6.5` |
| Bluegrass | -11.0 | 7.0 | 0.45 | `+1.0 +3.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Blues | -10.5 | 7.0 | 0.45 | `+3.0 +5.0 +4.0 +4.0 +2.5 +0.0 -2.0 -3.5 -5.0 -8.0` |
| Celtic / Nordic Folk | -11.5 | 8.0 | 0.45 | `+2.0 +4.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Flamenco | -10.5 | 7.0 | 0.42 | `+3.0 +5.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Bossa Nova | -13.0 | 8.5 | 0.42 | `+2.0 +4.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |


### Jazz & Classical (10)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Jazz | -12.8 | 9.0 | 0.42 | `+2.0 +4.0 +3.0 +3.0 +1.5 +0.0 -1.5 -3.5 -5.5 -9.0` |
| Modern Jazz / Fusion | -11.0 | 8.0 | 0.48 | `+3.0 +5.0 +4.0 +3.5 +1.5 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Big Band / Swing | -11.0 | 8.0 | 0.50 | `+2.0 +4.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Jazz / Classical | -18.0 | 12.0 | 0.40 | `-2.0 +0.0 +1.0 +2.0 +1.0 +0.0 -1.5 -3.5 -6.0 -10.0` |
| Classical | -18.0 | 13.0 | 0.42 | `-2.0 +0.0 +1.0 +2.0 +1.0 +0.0 -1.5 -3.5 -6.0 -10.0` |
| Baroque / Chamber | -18.5 | 14.0 | 0.40 | `-3.0 -1.0 +0.0 +1.5 +1.0 +0.0 -1.5 -3.5 -6.0 -10.5` |
| Orchestral / Film Score | -15.5 | 12.0 | 0.52 | `-1.0 +1.0 +2.0 +2.5 +1.0 +0.0 -1.5 -3.5 -5.5 -9.0` |
| Epic Trailer | -13.0 | 8.0 | 0.60 | `+5.0 +7.0 +6.0 +4.0 +1.0 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Opera | -17.0 | 13.0 | 0.38 | `-2.0 +0.0 +1.0 +2.0 +1.0 +0.0 -1.0 -3.0 -5.5 -9.5` |
| Choral | -17.0 | 12.0 | 0.48 | `-3.0 -1.0 +0.0 +1.5 +1.0 +0.0 -1.5 -3.5 -6.0 -10.0` |


### World (5)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Gamelan | -14.0 | 9.0 | 0.42 | `+1.0 +3.0 +3.0 +3.0 +1.5 +0.0 -1.5 -4.0 -7.0 -12.0` |
| Indian Classical | -15.0 | 11.0 | 0.38 | `+0.0 +2.0 +3.0 +3.0 +1.5 +0.0 -1.5 -3.5 -6.0 -10.0` |
| Taiko / Percussion | -11.0 | 8.0 | 0.52 | `+6.0 +8.0 +7.0 +4.0 +1.0 +0.0 -1.5 -3.0 -4.5 -7.0` |
| Desert Blues / Rai | -10.5 | 6.5 | 0.45 | `+3.0 +5.0 +4.0 +4.0 +2.0 +0.0 -1.5 -3.5 -5.0 -7.5` |
| Balkan Brass | -10.5 | 6.5 | 0.50 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.0 -4.0 -6.0` |


### Industrial / Dark (2)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Industrial / EBM | -9.0 | 4.0 | 0.48 | `+7.0 +9.0 +8.0 +4.0 +1.0 +0.0 -1.5 -3.0 -3.5 -5.5` |
| Darkwave / Goth | -10.0 | 6.0 | 0.52 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.5 -5.0 -8.0` |


### Screen / Stage (5)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Video Game OST | -13.5 | 8.0 | 0.55 | `+5.0 +7.0 +6.0 +4.0 +1.5 +0.0 -1.5 -3.0 -4.0 -6.0` |
| Anime OST | -10.5 | 6.5 | 0.56 | `+5.0 +7.0 +6.0 +3.5 +1.5 +0.0 -1.5 -3.0 -4.0 -5.5` |
| Marching Band | -11.0 | 7.0 | 0.48 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.0 -4.0 -6.5` |
| Kids / Lullaby | -14.0 | 7.0 | 0.40 | `+2.0 +4.0 +4.0 +3.5 +2.0 +0.0 -1.5 -3.5 -5.5 -8.5` |
| Karaoke / Backing Track | -11.0 | 5.0 | 0.45 | `+4.0 +6.0 +5.0 +4.0 +2.0 +0.0 -1.5 -3.5 -4.5 -7.0` |


### Spoken (5)

| Profil | LUFS | Dyn. (LU) | Largeur | Bandes (dB rel. 1 kHz) |
|---|---:|---:|---:|---|
| Spoken Word / Poetry | -16.0 | 6.0 | 0.20 | `-4.0 +0.0 +2.0 +3.0 +2.5 +0.0 -1.0 -3.0 -6.0 -10.0` |
| Podcast / Speech | -16.0 | 5.0 | 0.10 | `-8.0 -3.0 +0.0 +3.0 +3.0 +0.0 -1.0 -3.0 -8.0 -14.0` |
| Radio / Broadcast | -16.0 | 4.0 | 0.10 | `-10.0 -4.0 +0.0 +3.0 +3.0 +0.0 -1.0 -3.0 -8.0 -14.0` |
| Audiobook | -18.0 | 5.0 | 0.05 | `-10.0 -4.0 +0.0 +3.0 +3.0 +0.0 -1.0 -3.5 -9.0 -15.0` |
| ASMR | -22.0 | 4.0 | 0.55 | `-12.0 -6.0 +0.0 +3.0 +3.0 +0.0 -1.5 -4.0 -10.0 -16.0` |


Total : **126 profils**.
