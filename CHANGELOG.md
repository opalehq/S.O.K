# [1.8.0](https://github.com/opalehq/S.O.K/compare/v1.7.0...v1.8.0) (2026-12-23)

### Bug Fixes

* **apis:** send the OpenSubtitles key to that service only ([f9cb50f](https://github.com/opalehq/S.O.K/commit/f9cb50f736d9cc2b32cb7560f027b3752465b721))
* **books:** sort the comics to the folder picked on the page ([fa3ae39](https://github.com/opalehq/S.O.K/commit/fa3ae39adf826ebf0d423e9cd2cec3fbc5fa5161))
* **core:** keep movie editions and one series title in proposed names ([d97ae45](https://github.com/opalehq/S.O.K/commit/d97ae452a8f46664267588be02d63d3d4dd95fb3))
* **file-ops:** never give two files of a sort the same name ([718f55e](https://github.com/opalehq/S.O.K/commit/718f55e975f8ed26b136c60c267a80774af8ff38))
* **file-ops:** tell apart two series of one title ([e0a3cd9](https://github.com/opalehq/S.O.K/commit/e0a3cd9d419a51776db2ad6109f6a6a22ef46a37))
* **i18n:** write the space French puts before a colon ([47a9c59](https://github.com/opalehq/S.O.K/commit/47a9c595966c95a0ca60736de2686f15fc4fdec7))
* **movies:** keep the part of a movie in several files ([b2a01a6](https://github.com/opalehq/S.O.K/commit/b2a01a62d7d976796381505f89ea87651b77bfcc))
* **server:** encrypt the notification secrets in the database ([4479606](https://github.com/opalehq/S.O.K/commit/4479606384343e8b1363ee585e572b860680de9b))
* **server:** never fetch a moved or touched seedbox file twice ([72d3331](https://github.com/opalehq/S.O.K/commit/72d3331c670f4556025c3596f48e0e24ad5af65f))
* **server:** never tell a library check is ahead of its report ([8dbd6c7](https://github.com/opalehq/S.O.K/commit/8dbd6c75ecf351c20fc30da2571d768b423dc9e1))
* **server:** tell at once that a port speaks SFTP ([f33e775](https://github.com/opalehq/S.O.K/commit/f33e775c80578d8a7462aa034aa23a04e7cb2bb1))
* **server:** tell new seedbox files from moving ones and resend status ([bdd1bbd](https://github.com/opalehq/S.O.K/commit/bdd1bbdb822cb9ab5856530b4e4f75e6fcb69f47))
* **server:** write the French colon in the notifications ([18c4086](https://github.com/opalehq/S.O.K/commit/18c4086aab5cb6e1d01170192dfd81de080ec771))
* **server:** write the sizes of a notification in its language ([a5f3140](https://github.com/opalehq/S.O.K/commit/a5f314015cfdd31ee286f5a2fa2a4e653e8ffe30))
* **ui:** free the worker runner after every task ([e5c6af9](https://github.com/opalehq/S.O.K/commit/e5c6af982629a8f5fafd78c9bebea298574e9ee6))
* **web:** show the answer of the seedbox test on a phone ([ad1c807](https://github.com/opalehq/S.O.K/commit/ad1c807fcb6957115c44204d601f8670c99fd0b3))
* **web:** tidy the home, empty screens, history and folder texts ([1ad7e24](https://github.com/opalehq/S.O.K/commit/1ad7e2447f0b640616bb98e4ff8d13e6aafb2552))

### Features

* **file-ops:** take a subtitle track out of an mkv ([dc073cc](https://github.com/opalehq/S.O.K/commit/dc073cc89b9c0acb418784197c4c0796abfc0700))
* **file-ops:** write subtitles into an mkv ([4ccd311](https://github.com/opalehq/S.O.K/commit/4ccd3119be84be2d75789249f5652ef2b8df00eb))
* **music:** replace a FLAC with one of a higher real resolution ([9fe7963](https://github.com/opalehq/S.O.K/commit/9fe796361f90c8728625c1ef880778afafc812c5)), references [#231](https://github.com/opalehq/S.O.K/issues/231)
* **music:** show the suspect FLAC of a sort in the history ([bf6627c](https://github.com/opalehq/S.O.K/commit/bf6627c1f82ae5b5e559aac7bdc209b484ba0692))
* **organize:** leave a copy the library has, or send it to the trash ([84f2395](https://github.com/opalehq/S.O.K/commit/84f2395c80b51edefe8d53d0e0730faee5247736))
* **server:** add subtitles to a video of the library ([a7a7f79](https://github.com/opalehq/S.O.K/commit/a7a7f7938cae9b11ff66775315690d9632883fd7))
* **server:** ask what to fetch when a seedbox is first connected ([8a66db8](https://github.com/opalehq/S.O.K/commit/8a66db8c8dc3eb150631160a9d65c1794eb91af5))
* **server:** convert avi videos to mkv ([ac72148](https://github.com/opalehq/S.O.K/commit/ac721481dab9232b45ee5cb416ae111985db88b9))
* **server:** download the subtitles the sorted videos lack ([ba0f4e5](https://github.com/opalehq/S.O.K/commit/ba0f4e542ea988302cc90fe049cc7a8b8b0b1648))
* **server:** keep a list of everything the library holds ([8fb88ae](https://github.com/opalehq/S.O.K/commit/8fb88ae122a43320e0800298d3822445d53b330c))
* **server:** put the subtitles in the mkv of their video ([5d9d6e6](https://github.com/opalehq/S.O.K/commit/5d9d6e6e402701d9cd0a432f05424c6586803fee))
* **server:** rename files by hand ([d7862f6](https://github.com/opalehq/S.O.K/commit/d7862f6988e3e1f14d20600fd58740bbcb81e4d1))
* **server:** sort a download as soon as it is finished ([12f8c95](https://github.com/opalehq/S.O.K/commit/12f8c95cd539a57e541f3d84dbdce21c651049da))
* **video:** name the episodes without a code from TMDB ([a720a91](https://github.com/opalehq/S.O.K/commit/a720a91d679167e997b642b9b809070d33354883))
* **web:** add subtitles from the library page ([1e8c64a](https://github.com/opalehq/S.O.K/commit/1e8c64a0717b091fedc2e55b8aafb4fc77ab5b05))
* **web:** show the whole library as posters ([ddbdaeb](https://github.com/opalehq/S.O.K/commit/ddbdaeb962cc0035d7ac05978dc47d9ec0861660))

# [1.7.0](https://github.com/opalehq/S.O.K/compare/v1.6.1...v1.7.0) (2026-12-12)

### Bug Fixes

* **books:** read the volume title from ComicInfo, not a bare name ([d54776b](https://github.com/opalehq/S.O.K/commit/d54776bb3d7cf12b8724162943ffe1119d0a839d))
* **core:** find the albums deezer's search misses in the artist's list ([f3d4f91](https://github.com/opalehq/S.O.K/commit/f3d4f915ebbb709bcc2a08e81967ec8d49e94fed))
* **core:** name a track after the title its tags get ([74f7b92](https://github.com/opalehq/S.O.K/commit/74f7b92fc7dbdd37e2fa877fd3ed817d769669bb))
* **core:** stop the other searches when one fails ([bf7665d](https://github.com/opalehq/S.O.K/commit/bf7665d6b27b7b8b8823d60832204061e71077e5))
* **deps:** find packages automatically and ship resources in the wheel ([5c23889](https://github.com/opalehq/S.O.K/commit/5c2388940ed307534951b42050516a0035db5e15))
* **ui:** keep the library sheet out of its own window ([39f9070](https://github.com/opalehq/S.O.K/commit/39f907061c2230fbf5a368b3c8761d6dc28310b7))
* **ui:** keep the scene keys in view in a low window ([5004b60](https://github.com/opalehq/S.O.K/commit/5004b607bc158cc19eddd23a67d1989222f56954))
* **video:** skip generic TMDB season names such as "Series 1" ([ab2b7e7](https://github.com/opalehq/S.O.K/commit/ab2b7e74f0e70d9298742a9350fdba5455431966))
* **web:** keep the labels of the facts whole ([5965049](https://github.com/opalehq/S.O.K/commit/5965049fb335bea8c39cd794b980f8a1af4d69c2))
* **windows:** read the WM_NCHITTEST point as signed coordinates ([86cc972](https://github.com/opalehq/S.O.K/commit/86cc972f169f9cc0a956851614637dbbc13a19da))

### Features

* **books:** choose the book layout and the comics folder and format ([c48381a](https://github.com/opalehq/S.O.K/commit/c48381aa19e716e3b241e4e059383164a47838dc))
* **books:** file books by series and comics in their own folder ([944b0e9](https://github.com/opalehq/S.O.K/commit/944b0e97be27e4bc6f293e47f0836e21b46f2d4f))
* **books:** find comic series with AniList and Comic Vine ([aef311b](https://github.com/opalehq/S.O.K/commit/aef311badbb292517230ee84824f7c82bbd4b099))
* **books:** gather the volumes of a series under one row ([1449b7e](https://github.com/opalehq/S.O.K/commit/1449b7ed0cc9d43f9201c6413a80eb79a6b39acb))
* **books:** let the user say a PDF is a comic ([ab3c373](https://github.com/opalehq/S.O.K/commit/ab3c3738b1deef067b3e2b70afdaca6dc5136fb7))
* **books:** read the series of books and comics ([16e9c35](https://github.com/opalehq/S.O.K/commit/16e9c357c56377be16c2cdcb0973996dd3724d65)), references [#12](https://github.com/opalehq/S.O.K/issues/12)
* **books:** sort a comic no service knows from its own file ([6987477](https://github.com/opalehq/S.O.K/commit/698747731e85fa81d73613497dc2483f9c2da78a))
* **core:** check the library for duplicates, names and empty folders ([48c9f79](https://github.com/opalehq/S.O.K/commit/48c9f792cae897c976b019975458d81e63d86b11))
* **core:** compare a new copy with the one the library has ([46841fc](https://github.com/opalehq/S.O.K/commit/46841fce97c5aa6fedc8acae7de9a615cf70639f))
* **core:** compare a track with the copy the library has ([71c00ab](https://github.com/opalehq/S.O.K/commit/71c00aba63d4322b9d7dd5fbc1c68edb83325e1e))
* **core:** count the library for the home pages ([162ce8d](https://github.com/opalehq/S.O.K/commit/162ce8d7adbb38a60e82d682784acc3a9f751c87))
* **core:** fix what the library check finds, with undo and a trash ([ff7a4a1](https://github.com/opalehq/S.O.K/commit/ff7a4a1f61857c1b0f60990081d81fbad87fd75d))
* **core:** keep the library check of the desktop app ([18b4595](https://github.com/opalehq/S.O.K/commit/18b459536338fd9db620c60e94686b56904d16c7))
* **core:** look up a poster for each library finding ([385e129](https://github.com/opalehq/S.O.K/commit/385e129df3881c948d56ef84b1dd8edc961c7a0c))
* **core:** look up what series and albums lack in the library check ([e113a8d](https://github.com/opalehq/S.O.K/commit/e113a8d87e5ebf968e31586b8606b672e5aec167))
* **core:** read a library report back and look one item up again ([e5667c0](https://github.com/opalehq/S.O.K/commit/e5667c00482d3da3a4c40d14ee1c66158f009493))
* **core:** search by hand the series or album to identify ([29a4128](https://github.com/opalehq/S.O.K/commit/29a412811ec6389b517591d013ed0ef99ced51da))
* **core:** write the album tags into the tracks sorted ([81d9dab](https://github.com/opalehq/S.O.K/commit/81d9dab8232fded21f2dfd8cd21c4c2afc2d2b6f))
* **core:** write the series into the books and comics sorted ([10ed89e](https://github.com/opalehq/S.O.K/commit/10ed89e427b574e971bd63ef984a4a7b276daca8))
* **music:** check lossless tracks for a lossy source with trueflac ([5d40c4a](https://github.com/opalehq/S.O.K/commit/5d40c4a99b635123fa47ed96fa1a18e6ded8c8ac))
* **music:** flag suspect FLAC albums in the library check ([3d65dcf](https://github.com/opalehq/S.O.K/commit/3d65dcf020d92d5233a2c90abccaba09f2ad1bae))
* **music:** never let a suspect FLAC replace an MP3 on its own ([02fd4ed](https://github.com/opalehq/S.O.K/commit/02fd4ed9d4877d5eca28d0b3a65d3b9716788f38))
* **music:** show suspect FLAC albums in the app and the web interface ([3ed15b3](https://github.com/opalehq/S.O.K/commit/3ed15b3152b53e09306d980865ffcfe3863094ab))
* **server:** check the library, fix it and empty its trash at night ([dfa268e](https://github.com/opalehq/S.O.K/commit/dfa268e538fefdbf4ac8daf83ebc4cc7ba87c672))
* **server:** compare a new album with the tracks the library has ([9728dae](https://github.com/opalehq/S.O.K/commit/9728dae0b2e5ab02339c7afd7d6e9e2226f9ce56))
* **server:** compare new movies and episodes with the library ([3be8310](https://github.com/opalehq/S.O.K/commit/3be8310df59d49a2f0b350f97db13873d7076bfe))
* **server:** fetch the finished files of a seedbox ([d6181cc](https://github.com/opalehq/S.O.K/commit/d6181cc7d5d74aa871d6adfb439f048c15f8215e))
* **server:** keep the series of a book row and gather it on the web ([3226a35](https://github.com/opalehq/S.O.K/commit/3226a3574ff24615def409131dca8a0575ff8d0f))
* **server:** notification events, choices per target and summaries ([72e4c22](https://github.com/opalehq/S.O.K/commit/72e4c22841fcb29ec25a441c59ed2c25ddfe9f03))
* **server:** rich notifications and new targets ([ec86dd1](https://github.com/opalehq/S.O.K/commit/ec86dd1e0de2a872e0ac23e4a357f36d5d1a6226))
* **server:** settings, routes and timer of the seedbox ([6cda5a9](https://github.com/opalehq/S.O.K/commit/6cda5a9a4e48241f4f01235a5b871a857006179a))
* **server:** show your library on the analysis page ([5511df1](https://github.com/opalehq/S.O.K/commit/5511df107e03023ff27f5eb8ef37a0b15debab23))
* **ui:** compare an album with the tracks the library has ([b9454bd](https://github.com/opalehq/S.O.K/commit/b9454bdd0c36d2aa979ab937994311cee00887c2))
* **ui:** replace a copy with a better version on the desktop ([2c0f443](https://github.com/opalehq/S.O.K/commit/2c0f443dd93401436189d6bed0e48cf1f6f3887e))
* **ui:** search by hand a point to identify in the app ([0562e35](https://github.com/opalehq/S.O.K/commit/0562e3598db6774cccc943e424bc2236ced37ec3))
* **ui:** set the library trash delay and describe fixes in the history ([f5089ac](https://github.com/opalehq/S.O.K/commit/f5089acf9e1c0a995009852772c04f345b556f86))
* **ui:** show and set the series the books get ([80db4e9](https://github.com/opalehq/S.O.K/commit/80db4e9297643c2c3e5af75e57eef168f163c98c))
* **ui:** show and set the tags the tracks get ([a79f45d](https://github.com/opalehq/S.O.K/commit/a79f45d01ab78ea94eedbf82ca4db49305ea950f))
* **ui:** show the library check in the desktop app ([8ccccef](https://github.com/opalehq/S.O.K/commit/8ccccef4a9787806023ee9d747ed46d053289718))
* **ui:** show your library on the desktop home ([65eb5bc](https://github.com/opalehq/S.O.K/commit/65eb5bc5229d62deed3471f37df6e3e28805e32c))
* **ui:** sort all ready files from the home page ([208b2c9](https://github.com/opalehq/S.O.K/commit/208b2c9b6fa1b22bb5b5d45da5865bc2a188eda9))
* **web:** compare an album with the tracks the library has ([a46f84e](https://github.com/opalehq/S.O.K/commit/a46f84e358f6e7080fcac19e0096398ade263b5e))
* **web:** search by hand a point to identify ([ebac03b](https://github.com/opalehq/S.O.K/commit/ebac03b61bb78ed7726048f2ffe9df46f98f0521))
* **web:** set up each notification target and preview its messages ([f24848d](https://github.com/opalehq/S.O.K/commit/f24848d3d6c72bea512019d7a17033e2ed2546d4))
* **web:** set up the seedbox and follow its transfers ([71743ed](https://github.com/opalehq/S.O.K/commit/71743ed639f57ed2a05cea9e19ee6ece8e738a82))
* **web:** show and replace a copy the library already has ([68db8ea](https://github.com/opalehq/S.O.K/commit/68db8eab696a1610c54b1872285824875cf28beb))
* **web:** show and set the series the books get ([d43932b](https://github.com/opalehq/S.O.K/commit/d43932b1eab85f83e2def89955e61dfb83391ffe))
* **web:** show and set the tags the tracks get ([3b40acd](https://github.com/opalehq/S.O.K/commit/3b40acd4a566a92f87e82f2346a13d48cae0eea1))
* **web:** show the library check, its settings and its fixes ([61836e3](https://github.com/opalehq/S.O.K/commit/61836e3393499d0a56ab5c8801184fb266da628f))

## [1.6.1](https://github.com/opalehq/S.O.K/compare/v1.6.0...v1.6.1) (2026-12-02)

### Bug Fixes

* **core:** move to the opalehq organisation ([ce528e1](https://github.com/opalehq/S.O.K/commit/ce528e18b774bf71e78aa22f492f9060f78bef75))
* **core:** name Opale as the publisher instead of S.O.K Team ([6d5423f](https://github.com/opalehq/S.O.K/commit/6d5423f22b40e81ef27a775a8e7393fd70b50436))
* **ui:** link to the S.O.K site on sok.opalehq.dev ([7160129](https://github.com/opalehq/S.O.K/commit/7160129c83d437f60f9cc3b1b9effc86609f1a5f))
* **windows:** keep the settings and history in the user's folders ([537c30c](https://github.com/opalehq/S.O.K/commit/537c30cf1be56c3293cf6ecaebc7b331ba163f43))

# [1.6.0](https://github.com/SOKTeam/S.O.K/compare/v1.5.0...v1.6.0) (2026-11-28)

### Bug Fixes

* **apis:** ask Twitch for the IGDB token from the client ID and secret ([6c8cf65](https://github.com/SOKTeam/S.O.K/commit/6c8cf65f1042f480ef48e5a4eac21f16f4fd0450))
* **apis:** keep one session per event loop so pages can search at once ([1f8f922](https://github.com/SOKTeam/S.O.K/commit/1f8f922544ab3cdd5562b7d4f3885191fdb355d7))
* **config:** use the long form of the Windows install folder ([df4de00](https://github.com/SOKTeam/S.O.K/commit/df4de00bd60f1f6048fe2e1c548b81e8a9c0acba))
* **games:** keep the picture of each game found on RAWG ([6c54dae](https://github.com/SOKTeam/S.O.K/commit/6c54daebaed199c711b33579dabb21aa37ab99fe))
* **i18n:** say what the Movies page does with the movies it sorts ([4fa9848](https://github.com/SOKTeam/S.O.K/commit/4fa98487dafac4cab0da3fa2f9d743ecca7c964c))
* **macos:** tag the windows as sRGB so colors stay right on external screens ([0c2f59f](https://github.com/SOKTeam/S.O.K/commit/0c2f59f8db55ee51269bde283f7971852b37c3f9))
* **ui:** draw an even ring around the selection mark ([af34b12](https://github.com/SOKTeam/S.O.K/commit/af34b12c378052cca4a1cfd387b7a7eb2ac2f01b))
* **ui:** draw the window keys in the ink of the theme ([f7df218](https://github.com/SOKTeam/S.O.K/commit/f7df2184d5d9869811bb45ffe60e898c99da9d4d))
* **ui:** end the Settings page right after its last block ([93d3729](https://github.com/SOKTeam/S.O.K/commit/93d3729df65e08f381dfc7033bb98cdbdba2b955))
* **ui:** fade to the finished page, not to one still filling ([70a481c](https://github.com/SOKTeam/S.O.K/commit/70a481c2631d03da66b32332363f41fffaa692a6))
* **ui:** keep a click on the navigation from moving the window ([91bfe87](https://github.com/SOKTeam/S.O.K/commit/91bfe877834f4c62f1f38218ea951911b8c4b87f))
* **ui:** leave the assistant for the home page after its last step ([66afa6d](https://github.com/SOKTeam/S.O.K/commit/66afa6de25199697232d767a27e16fc2f1aff549))
* **ui:** let long folder paths wrap instead of leaving the screen ([77a8ee1](https://github.com/SOKTeam/S.O.K/commit/77a8ee14458524e22792f7124c61ddda7e84bddf))
* **ui:** let the last Settings blocks show their preview ([31f5659](https://github.com/SOKTeam/S.O.K/commit/31f5659a8e8eb636528e475900e51c379595b510))
* **ui:** make the Windows window opaque with native rounded corners ([bf22ae2](https://github.com/SOKTeam/S.O.K/commit/bf22ae2a112967e9ebe7a8c80dfd224ada9d4322))
* **ui:** place the window keys when their column takes its size ([0d523fc](https://github.com/SOKTeam/S.O.K/commit/0d523fc7f59028abc15d2b180fba83dce35b3f94))
* **ui:** put the password hint of the assistant under its line ([fe5cd0e](https://github.com/SOKTeam/S.O.K/commit/fe5cd0eecfc65560306d37f9f51852ae9dc5ea7f))
* **ui:** round the four corners of the Linux window ([b0bd89b](https://github.com/SOKTeam/S.O.K/commit/b0bd89bd72b029d74067626ad9dae56ff5f03e7f))
* **ui:** show every disk of the computer on the home page ([3c85c4c](https://github.com/SOKTeam/S.O.K/commit/3c85c4cc5ffa1c9accbeb8b8ca86f03acc3f5a95))
* **ui:** stop the gauge animation from crashing Qt offscreen ([d601019](https://github.com/SOKTeam/S.O.K/commit/d60101979b0e1696b2fede8f0b18059e7c2fa9c0))
* **ui:** stop the history file keys from flashing as windows ([71d7fc8](https://github.com/SOKTeam/S.O.K/commit/71d7fc841dd4c82f3f6e468d2d11eabad3f495e5))
* **ui:** stop the scroll of a right column from raising a TypeError ([0e7ed0e](https://github.com/SOKTeam/S.O.K/commit/0e7ed0e67e7100381e367b9e24a8c5266b878526))
* **ui:** use the gear of the desktop app for the Settings icon ([4762469](https://github.com/SOKTeam/S.O.K/commit/47624691a44fbfc0e59cf4b7bd3dc7eb546dd6b0))
* **windows:** maximize the window at once with the system's switch ([76a7aa3](https://github.com/SOKTeam/S.O.K/commit/76a7aa376fc1d081153005779d31f243a4c627ec))

### Features

* **apis:** ask TMDB and TVDB for the other titles and ids of a series ([a1c96d0](https://github.com/SOKTeam/S.O.K/commit/a1c96d081c413eefb11c7114c7ded865110e6792))
* **core:** find the folder a series already has in the library ([8eeefb5](https://github.com/SOKTeam/S.O.K/commit/8eeefb53307b9c783d42b5bd5acb5cd0057aaa6f))
* **file-ops:** add the language of subtitles and take those of a Subs folder ([d8eff17](https://github.com/SOKTeam/S.O.K/commit/d8eff17443a101e5e28ac09b1dc07a7c29ee0067))
* **file-ops:** convert the videos to MKV while the server renames them ([4b35023](https://github.com/SOKTeam/S.O.K/commit/4b35023ff458247ce976f2303e5ec0352425e8da))
* **file-ops:** read and fill in the languages of the tracks inside the videos ([195a8ff](https://github.com/SOKTeam/S.O.K/commit/195a8ffd3b36b002871f359f21936964fe2754bb))
* **file-ops:** refuse a server rename that would fill a disk ([6e6cb23](https://github.com/SOKTeam/S.O.K/commit/6e6cb2330817b37c91b232135138e13d4814b332))
* **file-ops:** write the movie and episode information into the videos ([8ab2f9f](https://github.com/SOKTeam/S.O.K/commit/8ab2f9f56b59d05aa8ff1cb053a681e1bb487074))
* **organize:** name a new season folder like the ones already there ([b6e5449](https://github.com/SOKTeam/S.O.K/commit/b6e544952d8ebc68844a8cc28aefdaa74028ae95))
* **server:** sort the rows released by hand at the next automatic check ([9e6d257](https://github.com/SOKTeam/S.O.K/commit/9e6d257bdbfd11246f6bf32ef9da839b0a7cbd9f))
* **ui:** fade from one page of the server to the next ([8457dd6](https://github.com/SOKTeam/S.O.K/commit/8457dd697a711d93bf41ef4c4d787422ca00c2ec))
* **ui:** fit the server to phones and tablets ([ddfc108](https://github.com/SOKTeam/S.O.K/commit/ddfc108807ac452867b76f7e820fe711e2365d4b))
* **ui:** lay the foundations of the server's new look ([152eddb](https://github.com/SOKTeam/S.O.K/commit/152eddbfa07a2d3abc40ad5696d65e6c0e0ffdc0))
* **ui:** let a series pick among the folders it already has ([a59806c](https://github.com/SOKTeam/S.O.K/commit/a59806c9675e4a83f3fe68b33d9604838f49e928))
* **ui:** let the open series fold its episodes ([b2900e9](https://github.com/SOKTeam/S.O.K/commit/b2900e985e76ae15b0279253736b24adeee1e775))
* **ui:** list every file of a rename to put any one back ([08d61a2](https://github.com/SOKTeam/S.O.K/commit/08d61a2d024cad4bc0fd64d220bed550c71ee8bc))
* **ui:** redraw the Analysis of the server in the new look ([ff843c8](https://github.com/SOKTeam/S.O.K/commit/ff843c8ca3bb1d56ac0f6e4c4696f75b85112fbf))
* **ui:** redraw the Books screen of the server ([316d5a8](https://github.com/SOKTeam/S.O.K/commit/316d5a86c178206ed9ce20b7dbb9647a6cfd0a2b))
* **ui:** redraw the Games screen and the empty screens of the server ([f2a2c48](https://github.com/SOKTeam/S.O.K/commit/f2a2c4816fd99415665f1deb731dd0259cc29998))
* **ui:** redraw the History of the server ([4f05f6d](https://github.com/SOKTeam/S.O.K/commit/4f05f6db374384dedb756ec1126f674cfc7e3d39))
* **ui:** redraw the login and add the first launch assistant ([737e693](https://github.com/SOKTeam/S.O.K/commit/737e6938925c34e7a60354ec85c8b4b0a1b4cbf6))
* **ui:** redraw the Movies screen of the server ([6e7a5e4](https://github.com/SOKTeam/S.O.K/commit/6e7a5e4fbf6851ec1171ad4e55a6f7926d55b074))
* **ui:** redraw the Music screen of the server ([08c390b](https://github.com/SOKTeam/S.O.K/commit/08c390b3677b34268283013f6e9df2e0df3e4edb))
* **ui:** redraw the Settings of the server ([072df6f](https://github.com/SOKTeam/S.O.K/commit/072df6f0c1bff311e4e8d5d56fd9e73fb5f96ce4))
* **ui:** redraw the TV Shows screen of the server ([bed6f7e](https://github.com/SOKTeam/S.O.K/commit/bed6f7e5c75d253011038637c67414586d7aaf15))
* **ui:** set the room kept free on each disk and explain a refused rename ([7e7b745](https://github.com/SOKTeam/S.O.K/commit/7e7b745d50ba76e5763134c6341c3c28e7a71594))
* **ui:** show the whole history paths under the mouse ([ce85e80](https://github.com/SOKTeam/S.O.K/commit/ce85e80e5791d2be310f0305e29db5568b596f55))
* **video:** put the episodes in the folder a series already has ([0364685](https://github.com/SOKTeam/S.O.K/commit/03646855632300cb482e382b1136280af5d53b20))

### Performance Improvements

* **ui:** read the history posters at the size they are drawn ([50d3650](https://github.com/SOKTeam/S.O.K/commit/50d365028f6c2b06faae2c55401f2482f4ce6975))

# [1.5.0](https://github.com/SOKTeam/S.O.K/compare/v1.4.0...v1.5.0) (2026-10-25)


### Bug Fixes

* **apis:** ask only for the Last.fm key ([a3c53d7](https://github.com/SOKTeam/S.O.K/commit/a3c53d77db07872e14d84d01197c4e3799114685))
* **config:** encrypt the Google Books and Fanart.tv keys ([a605722](https://github.com/SOKTeam/S.O.K/commit/a605722c4435ef9cad1c1c989194e8411d971190))
* **core:** end the new names without dots or spaces ([f127df4](https://github.com/SOKTeam/S.O.K/commit/f127df46f0d97fbb2a714a7bc1c9a02217a89636))
* **file-ops:** keep a movie among the episodes of several series a movie ([304004c](https://github.com/SOKTeam/S.O.K/commit/304004cdd8802d35fb790b7c5e055619043393a2))
* **music:** read album folders that end with release tags ([ae4281d](https://github.com/SOKTeam/S.O.K/commit/ae4281d9fa7d41ba9b0d6594b351303137d03595))
* **server:** search a file to check once its type is confirmed ([e96511e](https://github.com/SOKTeam/S.O.K/commit/e96511e89a63a8c26bd16c22b5bff95c09a78597))
* **ui:** save the API keys typed in the settings ([13ed88a](https://github.com/SOKTeam/S.O.K/commit/13ed88a1f7abcf8bb07e7a8d3342e9b8444cb0e3))
* **web:** write the file mode in each language, and the title of a group once ([ca8d04b](https://github.com/SOKTeam/S.O.K/commit/ca8d04bd0832ba9491caa889d54fa36c7e0f6f18))


### Features

* **config:** choose the folder of the settings with SOK_CONFIG_DIR ([eb4182b](https://github.com/SOKTeam/S.O.K/commit/eb4182b21bd6506a5c2a6db3399dc41dd3a78d66))
* **config:** let the environment keys win with SOK_ENV_KEYS_WIN ([ea52c81](https://github.com/SOKTeam/S.O.K/commit/ea52c8137fe12cb89cfad4678ceb2c730da4d4ee))
* **docker:** build and publish the S.O.K Server image ([45472fa](https://github.com/SOKTeam/S.O.K/commit/45472fa84ff621e3e97ec45403f5c170c529403f))
* **file-ops:** add the hard link and copy file modes ([8204f48](https://github.com/SOKTeam/S.O.K/commit/8204f48730e720b549e0c549847777a9f0a4a61f))
* **music:** read an album for the batch engine ([092333e](https://github.com/SOKTeam/S.O.K/commit/092333e7c4e70476c44619ebf4d27e3c9a794994))
* **server:** add the FastAPI application with its account and login ([27ce105](https://github.com/SOKTeam/S.O.K/commit/27ce1059a3b0e9813cfc2e6d7c9afc49639bc3d6))
* **server:** add the settings API ([de4bacd](https://github.com/SOKTeam/S.O.K/commit/de4bacd74d299aea37adb504900f1557fe4ec9fe))
* **server:** leave the files already processed out of the analyses ([6598d0a](https://github.com/SOKTeam/S.O.K/commit/6598d0a32a89a788318bbb97af0399e392a3e8b0))
* **server:** notify Discord, Jellyfin, Plex, a webhook or a script after a rename ([79f4c5b](https://github.com/SOKTeam/S.O.K/commit/79f4c5baf1f4680f53e8877778594370676103cd))
* **server:** pick the folders of the settings in a folder browser ([c42a6c0](https://github.com/SOKTeam/S.O.K/commit/c42a6c04c06a03d8f378ed7fd57caafb181e622f))
* **server:** prepare the server for its web interface ([c6eed5f](https://github.com/SOKTeam/S.O.K/commit/c6eed5fb06b49cc21398918749b30a6a9e1bc06a))
* **server:** rename the ready rows and undo them ([ff8d3df](https://github.com/SOKTeam/S.O.K/commit/ff8d3dfad335915310439d56329f65e1b1c30f3b))
* **server:** reset a forgotten password with SOK_RESET_PASSWORD ([8712cac](https://github.com/SOKTeam/S.O.K/commit/8712cac4faf0905200f5f7220aa0ca15ea5eb24f))
* **server:** scan the source folders and sort the files into rows ([1a70b8a](https://github.com/SOKTeam/S.O.K/commit/1a70b8a3bc96cd089e3ad73095f01b4e81eede86))
* **server:** search the movies and TV shows of an analysis ([f7e28a6](https://github.com/SOKTeam/S.O.K/commit/f7e28a6535f2cb0eb17a4ffa94ec2603e54e2d67))
* **server:** search the music, books and games of an analysis ([efd8063](https://github.com/SOKTeam/S.O.K/commit/efd806375686f92f77f14e5296c29cbc53bb2184))
* **server:** sort the new files of the source folders on their own ([6e43ae1](https://github.com/SOKTeam/S.O.K/commit/6e43ae1a8b34d352c2ee0a458104a4d713363ad6))
* **server:** tell the automatic renames in the history ([8a501c1](https://github.com/SOKTeam/S.O.K/commit/8a501c16df6bdc8d31157a9be43cc6df9ec6ae75))
* **server:** test the API key of a service ([e63113e](https://github.com/SOKTeam/S.O.K/commit/e63113ea4960282e147504096273a63565049586))
* **video:** move the subtitles of a video with it ([bbeac9a](https://github.com/SOKTeam/S.O.K/commit/bbeac9ae4f25a35e74515dfceac86ac2522e9fc7))
* **web:** add a demo of S.O.K Server for the website ([e54cd88](https://github.com/SOKTeam/S.O.K/commit/e54cd889ee694176c651a883e02c8fb37c0d1895))
* **web:** add the analysis page and the tabs of the media types ([5cb60a9](https://github.com/SOKTeam/S.O.K/commit/5cb60a9014cb41f01f5901a42323fbd04fc99dbd))
* **web:** add the light, orange and dark themes of the desktop app ([8b1b021](https://github.com/SOKTeam/S.O.K/commit/8b1b02120cf620c7079ead6947dcd64d5e008002))
* **web:** add the settings page ([dca5c21](https://github.com/SOKTeam/S.O.K/commit/dca5c219f71d42caa5c77fd95d02d9bce0284110))
* **web:** add the web interface with its setup and login pages ([f3b1eb6](https://github.com/SOKTeam/S.O.K/commit/f3b1eb69006d95c08ff96f44c2675866949f38d5))
* **web:** explain a hard link problem in a window ([8d10f2b](https://github.com/SOKTeam/S.O.K/commit/8d10f2b28e51890b0419a8f803b19be10ba66698))
* **web:** rename the rows, undo them, and list the processed files ([ac7053a](https://github.com/SOKTeam/S.O.K/commit/ac7053ab0e7a7a5653549b4e1d112b6aa052fae6))
* **web:** set the notifications in the settings ([726fea0](https://github.com/SOKTeam/S.O.K/commit/726fea08f93f04e992db9a2c6fd07190686330e5))
* **web:** show the analysis as a strip and a table of counts ([2f659c6](https://github.com/SOKTeam/S.O.K/commit/2f659c6d9fa451fe9d75ad50d3ddb391ec082006))
* **web:** show the history as one table per day ([a311c1e](https://github.com/SOKTeam/S.O.K/commit/a311c1e05d20132390c73abfb54f1f528c286f3c))
* **web:** show the rows of a tab as a table ([1c858b3](https://github.com/SOKTeam/S.O.K/commit/1c858b396304efedf577367bde2ee1c1d489348b))
* **web:** split the settings into tabs ([fcf03ba](https://github.com/SOKTeam/S.O.K/commit/fcf03ba8896a5e77d61974db7fde7af19e34bd09))
* **web:** turn on the automatic sorting and follow it ([81e2558](https://github.com/SOKTeam/S.O.K/commit/81e25585277d64db965098750b449754a8ef997f))

# [1.4.0](https://github.com/SOKTeam/S.O.K/compare/v1.3.1...v1.4.0) (2026-10-21)


### Bug Fixes

* **apis:** give their key to the free APIs that take one ([ca93d0b](https://github.com/SOKTeam/S.O.K/commit/ca93d0b52e5887e39b2395f2161e5f98e7352614))
* **apis:** report HTTP errors instead of empty results ([63c8272](https://github.com/SOKTeam/S.O.K/commit/63c8272229c62643e3206870281689e047d02137))
* **config:** remove the settings and variables that did nothing ([471bb16](https://github.com/SOKTeam/S.O.K/commit/471bb16319ba7194d858a209dcfe3e5ef751e20e))
* **core:** give the type checker the type of the folders to remove ([75074d2](https://github.com/SOKTeam/S.O.K/commit/75074d2c15f8bfb4c3947749e322e32215cf117c))
* **file-ops:** give detected groups the same title on every system ([6983c89](https://github.com/SOKTeam/S.O.K/commit/6983c8951dbd550ea5ddd883b9a58b1a4b372694))
* **games:** remove the console name at the end of RAWG titles ([0718da2](https://github.com/SOKTeam/S.O.K/commit/0718da252434bdf36db88554c3cf413bc3171b76))
* **games:** remove the release year at the end of RAWG titles ([6589e49](https://github.com/SOKTeam/S.O.K/commit/6589e4914efd28b6044a2851aa7c8d84a1c7747b))
* **macos:** download the update disk image from the update dialog ([4a22ccb](https://github.com/SOKTeam/S.O.K/commit/4a22ccb7bc0bdf9e72e957628acde43947c41edc))
* **movies:** keep rows at the top of the table ([78c38f3](https://github.com/SOKTeam/S.O.K/commit/78c38f3a63901d2bf4f8e810d87c72360217fa62))
* **music:** skip audio files whose tags cannot be read ([bc010de](https://github.com/SOKTeam/S.O.K/commit/bc010de1dd2d4e5eab91bc29d5e36d59a8b48d9f))
* **music:** stop putting tracks on compilations found by MusicBrainz ([70a2c04](https://github.com/SOKTeam/S.O.K/commit/70a2c0430a32798c9f9c25431ee667cc873264af))
* **ui:** draw progress bars with the app accent color ([51a0403](https://github.com/SOKTeam/S.O.K/commit/51a0403386558160492617015b2281ff40d75aa0))
* **ui:** give Windows and Linux their own toggle switch ([a5efb06](https://github.com/SOKTeam/S.O.K/commit/a5efb06d08c39fc4deb6e26e37048563eaa037d3))
* **video:** take the last year of a movie name, not a number of its title ([5285f1b](https://github.com/SOKTeam/S.O.K/commit/5285f1b999cf83e7ee0ccd7322800a128927340f))


### Features

* **books:** rename books in batches, like movies ([ba8b599](https://github.com/SOKTeam/S.O.K/commit/ba8b599a3e55b643769bfa1f9a7a4a00bfc2e548))
* **core:** match files in batches with a strict Ready status ([eb165aa](https://github.com/SOKTeam/S.O.K/commit/eb165aa86ea6e4aec4bdd400ca7cbd5fb649ab1c))
* **core:** record each rename in a history that can undo it ([ca481e7](https://github.com/SOKTeam/S.O.K/commit/ca481e7fcc38a0f81e5b5ec60fe8fd3b9d43be6a))
* **file-ops:** detect the media type of dropped files ([e337467](https://github.com/SOKTeam/S.O.K/commit/e33746764b6e61667ea316db6cafe97c1db82c08))
* **file-ops:** download posters and covers next to the organized files ([a88c43d](https://github.com/SOKTeam/S.O.K/commit/a88c43dd9045f9911d47833fc84a6947c622665e))
* **games:** rename games in batches, like movies and books ([12ab3ef](https://github.com/SOKTeam/S.O.K/commit/12ab3efd59a10a8196f7bc77f5cc66d6c3ef07f2))
* **music:** name album tracks with the music format, drop the Artist search ([4d36e7b](https://github.com/SOKTeam/S.O.K/commit/4d36e7b424658ec0ca195cd7efbe5e16b17e63f6))
* **music:** rename tracks in batches in a Tracks tab ([ccf6c8a](https://github.com/SOKTeam/S.O.K/commit/ccf6c8a0aa28eabba2d30ad37417ef6b187c2257))
* **music:** search tracks in the four music APIs ([d3f9a16](https://github.com/SOKTeam/S.O.K/commit/d3f9a166d6081aa0e4837503b29b151c876ff8e2))
* **organize:** add book and game name formats to the settings ([3cec65d](https://github.com/SOKTeam/S.O.K/commit/3cec65d6a3c3466876d95d51e65d964351477a5a))
* **organize:** read file names with patterns from the settings ([910d597](https://github.com/SOKTeam/S.O.K/commit/910d59729a650953babae25ae319eb75e8ea6466))
* **ui:** add a History page and an Undo button after each rename ([054bdad](https://github.com/SOKTeam/S.O.K/commit/054bdad93f573812b050d6abbc0ff9f11763776d))
* **ui:** explain API errors to the user in their language ([6010dd1](https://github.com/SOKTeam/S.O.K/commit/6010dd14cb56893622e107316a24a6de72de9e29))
* **ui:** open the files dropped on the home page in the batch pages ([807c796](https://github.com/SOKTeam/S.O.K/commit/807c7967f0f843d56efd5963786e61c0d7dd8569))
* **ui:** sort files dropped on the home page by media type ([086360f](https://github.com/SOKTeam/S.O.K/commit/086360fea747cd085c3bd2db7493ef706cf4c345))

## [1.3.1](https://github.com/SOKTeam/S.O.K/compare/v1.3.0...v1.3.1) (2026-10-16)


### Bug Fixes

* **core:** quit the app once the update installer is launched ([49e62d3](https://github.com/SOKTeam/S.O.K/commit/49e62d360e259945a58d59b3690f93c6850f5af8))
* **ui:** cancel the previous search instead of waiting for it ([6e90cdf](https://github.com/SOKTeam/S.O.K/commit/6e90cdf5b607091dacebe64f8ee58e81025159c5))
* **ui:** show the update dialog with the theme colors ([c551bf0](https://github.com/SOKTeam/S.O.K/commit/c551bf08ae1203390b2145a9d878157ce2dba43b))

# [1.3.0](https://github.com/SOKTeam/S.O.K/compare/v1.2.0...v1.3.0) (2026-10-16)


### Bug Fixes

* **apis:** give the type checker a non-optional session ([031323c](https://github.com/SOKTeam/S.O.K/commit/031323c0ded735ceb39f401a1a9300ef47822db4))
* **apis:** open a new HTTP session for each search worker ([c8aef12](https://github.com/SOKTeam/S.O.K/commit/c8aef12e479899f45273afb5e070a5ef5086c849))
* **deps:** declare python-dotenv as a runtime dependency ([7afcd92](https://github.com/SOKTeam/S.O.K/commit/7afcd92379a3dc09ed4170dad971b1d3260cbd3d))
* **linux:** give unstyled text the theme colors ([2d1bc59](https://github.com/SOKTeam/S.O.K/commit/2d1bc5943c5c56728d398c28b12620a0acbcec38))
* **linux:** ship the X11 helper libraries and unpack appimagetool ([c68e83e](https://github.com/SOKTeam/S.O.K/commit/c68e83e103489b8530c64d6d08cf35dfa37a77c9))
* **organize:** list the files of a source folder in order ([64d4382](https://github.com/SOKTeam/S.O.K/commit/64d438227a80a40aadd4018f5f907d4092924d94))
* **ui:** color the home subtitle with the theme ([7ecbc4b](https://github.com/SOKTeam/S.O.K/commit/7ecbc4b857d1862cfe3524149340f6be0c3490fc)), closes [#8A8A8E](https://github.com/SOKTeam/S.O.K/issues/8A8A8E)
* **ui:** draw search results whose date or title is null ([9b68a7a](https://github.com/SOKTeam/S.O.K/commit/9b68a7a100b9f37df3be55221f8ae0ed08392935))
* **ui:** run worker callbacks in the GUI thread ([a9a438e](https://github.com/SOKTeam/S.O.K/commit/a9a438e8d7b66d2e8af64ab1087fa40111a2ad2b))
* **ui:** stop the app from aborting while search results reload ([f564870](https://github.com/SOKTeam/S.O.K/commit/f5648708766371513962bb76593aa978f8932f91))
* **video:** name episodes in the language chosen in settings ([aa08275](https://github.com/SOKTeam/S.O.K/commit/aa08275a61d0a514fc4207f2ceb521857887cfab))
* **windows:** name the installer with a three-part version ([31a874d](https://github.com/SOKTeam/S.O.K/commit/31a874dd77758679e604d86cbc021f02c77ff683))


### Features

* **linux:** add S.O.K to the applications menu ([902dccd](https://github.com/SOKTeam/S.O.K/commit/902dccdba786a0acc91a9b895aa1d2bb6cef4648))
* **linux:** attach the AppImages to each release ([3034799](https://github.com/SOKTeam/S.O.K/commit/3034799ec01e2fe93e1ea0169f4d8fc7c0641920))
* **linux:** build an AppImage on GitHub Actions ([5a3b67d](https://github.com/SOKTeam/S.O.K/commit/5a3b67dc5a1ab1c405e3334d0237719259d18710))
* **linux:** build an arm64 AppImage too ([e404251](https://github.com/SOKTeam/S.O.K/commit/e404251e28c290692300c55da1ba18dac59fa55a))
* **linux:** bundle Inter, add the app icon and desktop entry ([ecb70d0](https://github.com/SOKTeam/S.O.K/commit/ecb70d078f07f3e96fdb1823112a8477ecd64e07))
* **linux:** list the mounted disks on the home page ([5b04f42](https://github.com/SOKTeam/S.O.K/commit/5b04f4273a4613956e9617498d1a1f61ad68dc35))
* **linux:** move and resize the frameless window through the system ([6496d5c](https://github.com/SOKTeam/S.O.K/commit/6496d5cbd906ae28dbafb3e48d728347377f10ea))
* **linux:** store user data and logs in XDG folders ([cff5c25](https://github.com/SOKTeam/S.O.K/commit/cff5c256cbc8c8c2d4ebf83d26b26e27206cb230))
* **linux:** update the AppImage in place ([7e87296](https://github.com/SOKTeam/S.O.K/commit/7e87296a93969f1353a128a934bb97821e9a4927))


### Performance Improvements

* **ui:** download each search poster only once ([10431eb](https://github.com/SOKTeam/S.O.K/commit/10431ebd6d80c8912d3ea0d7dfd6a729f8d82532))

# [1.2.0](https://github.com/SOKTeam/S.O.K/compare/v1.1.0...v1.2.0) (2026-09-26)


### Bug Fixes

* **file-ops:** replace existing destination files when organizing ([341cd81](https://github.com/SOKTeam/S.O.K/commit/341cd815b595bb15619cb269c9a6fdd47e436fe5))
* **file-ops:** support moves across different drives ([23f7a04](https://github.com/SOKTeam/S.O.K/commit/23f7a0460cf8d6912f4411f031dffba7a2e84892))
* **i18n:** add missing translation keys ([ad67825](https://github.com/SOKTeam/S.O.K/commit/ad678254d8ddb4ec3f2cb4f3f9c84d54794a94a6))
* **macos:** give the sidebar more room ([33815f9](https://github.com/SOKTeam/S.O.K/commit/33815f9dc04689c6b6eeae0af4db71379f50f9b9))
* **macos:** keep settings and logs outside the app bundle ([9aeaae3](https://github.com/SOKTeam/S.O.K/commit/9aeaae395fb0e9d72c240ab5e242f2b684e21d70))
* **macos:** keep the window title centered in built apps ([fb4fb94](https://github.com/SOKTeam/S.O.K/commit/fb4fb94d24ccdc9b9cdfed51fbe51297b23106b9))
* **macos:** match the native chrome to a forced theme ([f1fe41d](https://github.com/SOKTeam/S.O.K/commit/f1fe41d4adaa7fad4c4947473738c1be0662ecc6))
* **macos:** show the page name in the native window title ([e4a2dc6](https://github.com/SOKTeam/S.O.K/commit/e4a2dc6d5b5a22bbbdb2cae5fc8a23d048d4ad80))
* **movies:** scan folders dropped on the movies page ([b332af2](https://github.com/SOKTeam/S.O.K/commit/b332af2378c59c28833e665c80a8c2648bac5ead))
* **organize:** support organizing music, books and games ([54c9b37](https://github.com/SOKTeam/S.O.K/commit/54c9b378c2c2912f035b0f3d8988e818a9f959f1))
* **tools:** make verify_i18n detect tr() calls ([c0c9bf9](https://github.com/SOKTeam/S.O.K/commit/c0c9bf99e45303e9704e33c92a56c02b6b01a97a))
* **ui:** show a single dialog when a background task fails ([7ee4357](https://github.com/SOKTeam/S.O.K/commit/7ee4357812bd96653ff3c5ec2a0a9aa7acb14a3c))
* **ui:** stop a blank window flashing at startup on Windows ([eba919a](https://github.com/SOKTeam/S.O.K/commit/eba919ad8ef7a2f65d644dac70049e2a06721ccf))
* **ui:** use default folders from settings as destination ([9807b77](https://github.com/SOKTeam/S.O.K/commit/9807b77401a07eced9b087ce109e10c185672877))
* **ui:** use the real macOS system font family name ([9fdc4c5](https://github.com/SOKTeam/S.O.K/commit/9fdc4c57aefaf4ac113f2b38da9345cfbe397395))
* **video:** match video extensions case-insensitively ([bda772f](https://github.com/SOKTeam/S.O.K/commit/bda772f37b4bcf4c3d9d435c314b9e8439b4e3b2))
* **video:** move files in organize_files without a progress callback ([28798c7](https://github.com/SOKTeam/S.O.K/commit/28798c781df3170f83f8530d271cac189e4de5b3))


### Features

* **macos:** add a native menu bar with standard shortcuts ([4bdbf35](https://github.com/SOKTeam/S.O.K/commit/4bdbf356d4e213c6154b1f900ff79679ff042b9a))
* **macos:** add a white and gray light palette ([1022b7c](https://github.com/SOKTeam/S.O.K/commit/1022b7c7f253a36c43053fcc8f91fb043608674c))
* **macos:** add an option to use the system accent color ([6018167](https://github.com/SOKTeam/S.O.K/commit/6018167477415565db4458d6c71c792280df1f5d))
* **macos:** bounce the Dock icon when a task ends in the background ([e02d360](https://github.com/SOKTeam/S.O.K/commit/e02d36042f07fedb3140ae97e6f5b44b3a56286a))
* **macos:** download the disk image when updating ([4e96d43](https://github.com/SOKTeam/S.O.K/commit/4e96d43c67b5672fc0a5d9c7245cf28ac74f46bd))
* **macos:** draw a proper macOS app icon ([cb54744](https://github.com/SOKTeam/S.O.K/commit/cb54744ec5f8e7e7c04f1f2812504e89df18e6bf))
* **macos:** follow the system light/dark appearance ([38d8005](https://github.com/SOKTeam/S.O.K/commit/38d800506ac74373f028dba08ef37f5b087a1348))
* **macos:** give the sidebar a Finder look ([20f5247](https://github.com/SOKTeam/S.O.K/commit/20f5247ad005d1d70cf239b6715a33e2beb22c1c))
* **macos:** keep the native scroll bars ([6d44f64](https://github.com/SOKTeam/S.O.K/commit/6d44f648a9b8421ea35a914758dd2ad5b1a9c72f))
* **macos:** list the startup disk and mounted volumes ([0cdc1f5](https://github.com/SOKTeam/S.O.K/commit/0cdc1f55684acdf897b7a047c83bd1fcfeef04bc))
* **macos:** offer to show the destination in the Finder ([3e457af](https://github.com/SOKTeam/S.O.K/commit/3e457af987dbd408e530671bd2bdbffaf3834048))
* **macos:** show message boxes as window sheets ([1b1061b](https://github.com/SOKTeam/S.O.K/commit/1b1061b474b995be165ea0afbf0535244aacb6d3))
* **macos:** use Mac sizes and sentence-case headings ([6f03935](https://github.com/SOKTeam/S.O.K/commit/6f039352ce36fe76f16e72416dbb601c977ff0aa))
* **macos:** use the native window with traffic lights ([4bc04b0](https://github.com/SOKTeam/S.O.K/commit/4bc04b03518a514a523de059b0f1f0f558d353f6))

# [1.1.0](https://github.com/SOKTeam/S.O.K/compare/v1.0.1...v1.1.0) (2026-06-02)


### Features

* **ui:** add dedicated movies page with batch rename ([1f0be8e](https://github.com/SOKTeam/S.O.K/commit/1f0be8e7ae40645d68a12f18809c2a0c24e6b72b))

## [1.0.1](https://github.com/SOKTeam/S.O.K/compare/v1.0.0...v1.0.1) (2026-05-05)


### Bug Fixes

* **ui:** resolve organize hang, fullscreen ghost bar and broaden series regex ([#1](https://github.com/SOKTeam/S.O.K/issues/1)) ([eb261f3](https://github.com/SOKTeam/S.O.K/commit/eb261f39e23e34c488794206ac417d31ef2f4a03))

# 1.0.0 (2026-01-04)


### Features

* **core:** initial S.O.K v1.0.0 release ([11cb1ee](https://github.com/SOKTeam/S.O.K/commit/11cb1ee7a4be476aa57be4a308bec3d36a53ec73))

# 1.0.0 (2026-01-04)


### Features

* **core:** initial S.O.K v1.0.0 release ([3967b42](https://github.com/SOKTeam/S.O.K/commit/3967b42699bc86dabef12d97c8a6bd4e238e5d39))
