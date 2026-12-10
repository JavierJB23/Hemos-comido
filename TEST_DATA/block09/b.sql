BEGIN TRANSACTION;
CREATE TABLE active_plan_pantry (
                        plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                        item_key TEXT NOT NULL,
                        entry_kind TEXT NOT NULL CHECK(entry_kind IN ('QUANTIFIED','PANTRY')),
                        available_quantity TEXT NULL,
                        boolean_have INTEGER NOT NULL DEFAULT 0 CHECK(boolean_have IN (0,1)),
                        unit TEXT NULL,
                        PRIMARY KEY(plan_id, item_key)
                    );
INSERT INTO "active_plan_pantry" VALUES(1,'ingredient:pechuga de pollo:mass','QUANTIFIED','250',0,'g');
CREATE TABLE active_weekly_plan (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        start_date TEXT NOT NULL,
                        generation_seed INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    , period_type TEXT NOT NULL DEFAULT 'weekly' CHECK(period_type IN ('weekly','biweekly','monthly')));
INSERT INTO "active_weekly_plan" VALUES(1,'2026-12-08',91,'2026-12-10T19:27:55.527591+00:00','2026-12-10T19:27:55.624585+00:00','monthly');
CREATE TABLE "active_weekly_plan_slots" (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 29),
                slot_date TEXT NOT NULL,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT,
                is_locked INTEGER NOT NULL DEFAULT 0 CHECK(is_locked IN (0,1)),
                UNIQUE(plan_id, slot_date, meal_type), UNIQUE(plan_id, day_index, meal_type));
INSERT INTO "active_weekly_plan_slots" VALUES(1,1,0,'2026-12-08','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(2,1,0,'2026-12-08','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(3,1,10,'2026-12-18','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(4,1,10,'2026-12-18','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(5,1,11,'2026-12-19','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(6,1,11,'2026-12-19','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(7,1,12,'2026-12-20','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(8,1,12,'2026-12-20','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(9,1,13,'2026-12-21','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(10,1,13,'2026-12-21','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(11,1,14,'2026-12-22','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(12,1,14,'2026-12-22','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(13,1,15,'2026-12-23','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(14,1,15,'2026-12-23','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(15,1,16,'2026-12-24','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(16,1,16,'2026-12-24','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(17,1,17,'2026-12-25','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(18,1,17,'2026-12-25','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(19,1,18,'2026-12-26','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(20,1,18,'2026-12-26','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(21,1,19,'2026-12-27','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(22,1,19,'2026-12-27','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(23,1,1,'2026-12-09','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(24,1,1,'2026-12-09','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(25,1,20,'2026-12-28','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(26,1,20,'2026-12-28','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(27,1,21,'2026-12-29','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(28,1,21,'2026-12-29','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(29,1,22,'2026-12-30','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(30,1,22,'2026-12-30','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(31,1,23,'2026-12-31','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(32,1,23,'2026-12-31','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(33,1,24,'2027-01-01','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(34,1,24,'2027-01-01','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(35,1,25,'2027-01-02','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(36,1,25,'2027-01-02','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(37,1,26,'2027-01-03','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(38,1,26,'2027-01-03','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(39,1,27,'2027-01-04','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(40,1,27,'2027-01-04','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(41,1,28,'2027-01-05','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(42,1,28,'2027-01-05','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(43,1,29,'2027-01-06','CENA',1,1);
INSERT INTO "active_weekly_plan_slots" VALUES(44,1,29,'2027-01-06','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(45,1,2,'2026-12-10','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(46,1,2,'2026-12-10','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(47,1,3,'2026-12-11','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(48,1,3,'2026-12-11','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(49,1,4,'2026-12-12','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(50,1,4,'2026-12-12','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(51,1,5,'2026-12-13','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(52,1,5,'2026-12-13','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(53,1,6,'2026-12-14','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(54,1,6,'2026-12-14','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(55,1,7,'2026-12-15','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(56,1,7,'2026-12-15','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(57,1,8,'2026-12-16','CENA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(58,1,8,'2026-12-16','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(59,1,9,'2026-12-17','CENA',1,0);
INSERT INTO "active_weekly_plan_slots" VALUES(60,1,9,'2026-12-17','COMIDA',5,0);
CREATE TABLE hc_sync_identity(local_id INTEGER PRIMARY KEY,global_id TEXT NOT NULL UNIQUE,export_id TEXT NOT NULL UNIQUE);
INSERT INTO "hc_sync_identity" VALUES(1,'2fd0ac039dc4413383033ad5a662a96b','4');
INSERT INTO "hc_sync_identity" VALUES(2,'5f6650dc8d7949cd8ae1ec27dead3f0f','1');
INSERT INTO "hc_sync_identity" VALUES(3,'91f85112b5f94de287017220905cb81c','5');
INSERT INTO "hc_sync_identity" VALUES(4,'c2b78dc263f44f29a6943b0e1a9268cc','3');
INSERT INTO "hc_sync_identity" VALUES(5,'c9f132688b4b4f86bf91a17b2354fbe1','2');
CREATE TABLE hc_sync_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO "hc_sync_meta" VALUES('protocol','1');
INSERT INTO "hc_sync_meta" VALUES('head','455b8a417477561604389986916e6a920c6f9a37e32017fd5bdc22aabe71ab82');
INSERT INTO "hc_sync_meta" VALUES('device','a658dabd0f9e4544ab722a54aa9ddaaf');
INSERT INTO "hc_sync_meta" VALUES('plan_marker','2026-12-10T19:27:55.527591+00:00|monthly|2026-12-08');
INSERT INTO "hc_sync_meta" VALUES('plan_instance','b928b69e6f6d4aa69d0af02846e04307');
INSERT INTO "hc_sync_meta" VALUES('house','3516c66b22fe40f4bac1f44b0c91f9a3');
INSERT INTO "hc_sync_meta" VALUES('pairing','HC7-NRbGayL-QPS6wfRLDJH5owk_9_4Z8HeizVLUjWIRvFKZEV9PNaT3l7WjizkIxgyT');
INSERT INTO "hc_sync_meta" VALUES('peer','388dfb148e49495ab34d19e1a4ad5c82');
INSERT INTO "hc_sync_meta" VALUES('peer_public','a1708a31bb6bf506dec180556ebada02b17313499e821981df961b050214e4d2');
INSERT INTO "hc_sync_meta" VALUES('paused','0');
INSERT INTO "hc_sync_meta" VALUES('last_peer','["388dfb148e49495ab34d19e1a4ad5c82", "127.0.0.1", 42667]');
INSERT INTO "hc_sync_meta" VALUES('peer_name','Javi 😊');
INSERT INTO "hc_sync_meta" VALUES('peer_name_device','388dfb148e49495ab34d19e1a4ad5c82');
INSERT INTO "hc_sync_meta" VALUES('device_private','9c14190c7230cc1079eb4496b4032d9c1c6cc2a06adfcb06baaa778e9aed1a96');
INSERT INTO "hc_sync_meta" VALUES('display_name','Alba ❤️');
CREATE TABLE hc_sync_revisions(id TEXT PRIMARY KEY,body TEXT NOT NULL,state BLOB NOT NULL);
INSERT INTO "hc_sync_revisions" VALUES('455b8a417477561604389986916e6a920c6f9a37e32017fd5bdc22aabe71ab82','{"delta":{"plan":{"header":{"created_at":"2026-12-10T19:27:55.527591+00:00","generation_seed":91,"period_type":"monthly","start_date":"2026-12-08"},"instance":"b928b69e6f6d4aa69d0af02846e04307","slots":{"0:CENA":{"date":"2026-12-08","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"0:COMIDA":{"date":"2026-12-08","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"10:CENA":{"date":"2026-12-18","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"10:COMIDA":{"date":"2026-12-18","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"11:CENA":{"date":"2026-12-19","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"11:COMIDA":{"date":"2026-12-19","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"12:CENA":{"date":"2026-12-20","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"12:COMIDA":{"date":"2026-12-20","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"13:CENA":{"date":"2026-12-21","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"13:COMIDA":{"date":"2026-12-21","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"14:CENA":{"date":"2026-12-22","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"14:COMIDA":{"date":"2026-12-22","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"15:CENA":{"date":"2026-12-23","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"15:COMIDA":{"date":"2026-12-23","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"16:CENA":{"date":"2026-12-24","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"16:COMIDA":{"date":"2026-12-24","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"17:CENA":{"date":"2026-12-25","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"17:COMIDA":{"date":"2026-12-25","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"18:CENA":{"date":"2026-12-26","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"18:COMIDA":{"date":"2026-12-26","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"19:CENA":{"date":"2026-12-27","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"19:COMIDA":{"date":"2026-12-27","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"1:CENA":{"date":"2026-12-09","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"1:COMIDA":{"date":"2026-12-09","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"20:CENA":{"date":"2026-12-28","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"20:COMIDA":{"date":"2026-12-28","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"21:CENA":{"date":"2026-12-29","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"21:COMIDA":{"date":"2026-12-29","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"22:CENA":{"date":"2026-12-30","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"22:COMIDA":{"date":"2026-12-30","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"23:CENA":{"date":"2026-12-31","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"23:COMIDA":{"date":"2026-12-31","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"24:CENA":{"date":"2027-01-01","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"24:COMIDA":{"date":"2027-01-01","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"25:CENA":{"date":"2027-01-02","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"25:COMIDA":{"date":"2027-01-02","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"26:CENA":{"date":"2027-01-03","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"26:COMIDA":{"date":"2027-01-03","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"27:CENA":{"date":"2027-01-04","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"27:COMIDA":{"date":"2027-01-04","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"28:CENA":{"date":"2027-01-05","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"28:COMIDA":{"date":"2027-01-05","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"29:CENA":{"date":"2027-01-06","locked":1,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"29:COMIDA":{"date":"2027-01-06","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"2:CENA":{"date":"2026-12-10","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"2:COMIDA":{"date":"2026-12-10","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"3:CENA":{"date":"2026-12-11","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"3:COMIDA":{"date":"2026-12-11","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"4:CENA":{"date":"2026-12-12","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"4:COMIDA":{"date":"2026-12-12","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"5:CENA":{"date":"2026-12-13","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"5:COMIDA":{"date":"2026-12-13","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"6:CENA":{"date":"2026-12-14","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"6:COMIDA":{"date":"2026-12-14","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"7:CENA":{"date":"2026-12-15","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"7:COMIDA":{"date":"2026-12-15","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"},"8:CENA":{"date":"2026-12-16","locked":0,"recipe":"c2b78dc263f44f29a6943b0e1a9268cc"},"8:COMIDA":{"date":"2026-12-16","locked":0,"recipe":"5f6650dc8d7949cd8ae1ec27dead3f0f"},"9:CENA":{"date":"2026-12-17","locked":0,"recipe":"2fd0ac039dc4413383033ad5a662a96b"},"9:COMIDA":{"date":"2026-12-17","locked":0,"recipe":"c9f132688b4b4f86bf91a17b2354fbe1"}},"stock":{"ingredient:pechuga de pollo:mass":{"available_quantity":"250","boolean_have":0,"entry_kind":"QUANTIFIED","unit":"g"}}},"recipes":{"2fd0ac039dc4413383033ad5a662a96b":{"core":{"created_at":"2026-12-10T19:27:55.496162+00:00","fingerprint":"e9a682d0c56e06a01f5a980bfbb8213f07174684c09700e0334839806703d777","kcal":null,"meal_type":"CENA","name":"Merluza","name_key":"merluza","updated_at":"2026-12-10T19:27:55.496162+00:00"},"export_id":4,"ingredients":[{"name":"Pechuga de pollo","parse_status":"OK","position":1,"quantity_value":"250","raw_text":"Pechuga de pollo: 250 g","unit_normalized":"g","unit_raw":"g"},{"name":"Tomate cherry","parse_status":"OK","position":2,"quantity_value":"14","raw_text":"Tomate cherry: 14 unidad","unit_normalized":"unidad","unit_raw":"unidad"},{"name":"Aceite de oliva virgen extra","parse_status":"OK","position":3,"quantity_value":"10","raw_text":"Aceite de oliva virgen extra: 10 ml","unit_normalized":"ml","unit_raw":"ml"},{"name":"Orégano","parse_status":"OK","position":4,"quantity_value":null,"raw_text":"Orégano:  al gusto","unit_normalized":"al gusto","unit_raw":"al gusto"},{"name":"Guarnición especial","parse_status":"OK","position":5,"quantity_value":null,"raw_text":"Guarnición especial:  opcional","unit_normalized":"opcional","unit_raw":"opcional"},{"name":"Producto sin cantidad","parse_status":"OK","position":6,"quantity_value":null,"raw_text":"Producto sin cantidad","unit_normalized":null,"unit_raw":null}],"note":{"content":"<p style=\"white-space:pre-wrap\"><b>Calentar</b> <span style=\"font-size:18pt\">suavemente</span></p><ol><li style=\"white-space:pre-wrap\">Mezclar</li></ol>","content_format":"html","updated_at":"2026-12-10T19:27:55.496162+00:00"}},"5f6650dc8d7949cd8ae1ec27dead3f0f":{"core":{"created_at":"2026-12-10T19:27:55.487518+00:00","fingerprint":"0c2000d7fa7be30fbbc90a6fd7f7428283cc710db6bff5b89983a571cc59cd81","kcal":null,"meal_type":"COMIDA","name":"🍕 Pizza casera","name_key":"🍕 pizza casera","updated_at":"2026-12-10T19:27:55.487518+00:00"},"export_id":1,"ingredients":[{"name":"Pechuga de pollo","parse_status":"OK","position":1,"quantity_value":"250","raw_text":"Pechuga de pollo: 250 g","unit_normalized":"g","unit_raw":"g"},{"name":"Tomate cherry","parse_status":"OK","position":2,"quantity_value":"14","raw_text":"Tomate cherry: 14 unidad","unit_normalized":"unidad","unit_raw":"unidad"},{"name":"Aceite de oliva virgen extra","parse_status":"OK","position":3,"quantity_value":"10","raw_text":"Aceite de oliva virgen extra: 10 ml","unit_normalized":"ml","unit_raw":"ml"},{"name":"Orégano","parse_status":"OK","position":4,"quantity_value":null,"raw_text":"Orégano:  al gusto","unit_normalized":"al gusto","unit_raw":"al gusto"},{"name":"Guarnición especial","parse_status":"OK","position":5,"quantity_value":null,"raw_text":"Guarnición especial:  opcional","unit_normalized":"opcional","unit_raw":"opcional"},{"name":"Producto sin cantidad","parse_status":"OK","position":6,"quantity_value":null,"raw_text":"Producto sin cantidad","unit_normalized":null,"unit_raw":null}],"note":{"content":"<p style=\"white-space:pre-wrap\"><b>Calentar</b> <span style=\"font-size:18pt\">suavemente</span></p><ol><li style=\"white-space:pre-wrap\">Mezclar</li></ol>","content_format":"html","updated_at":"2026-12-10T19:27:55.487518+00:00"}},"91f85112b5f94de287017220905cb81c":{"core":{"created_at":"2026-12-10T19:27:55.503100+00:00","fingerprint":"13c6a535fbc38a64131b7b25548084f336a6566bf5357805093d80eb40208eb2","kcal":null,"meal_type":"DULCES","name":"Galletas 🍪","name_key":"galletas 🍪","updated_at":"2026-12-10T19:27:55.503100+00:00"},"export_id":5,"ingredients":[{"name":"Pechuga de pollo","parse_status":"OK","position":1,"quantity_value":"250","raw_text":"Pechuga de pollo: 250 g","unit_normalized":"g","unit_raw":"g"},{"name":"Tomate cherry","parse_status":"OK","position":2,"quantity_value":"14","raw_text":"Tomate cherry: 14 unidad","unit_normalized":"unidad","unit_raw":"unidad"},{"name":"Aceite de oliva virgen extra","parse_status":"OK","position":3,"quantity_value":"10","raw_text":"Aceite de oliva virgen extra: 10 ml","unit_normalized":"ml","unit_raw":"ml"},{"name":"Orégano","parse_status":"OK","position":4,"quantity_value":null,"raw_text":"Orégano:  al gusto","unit_normalized":"al gusto","unit_raw":"al gusto"},{"name":"Guarnición especial","parse_status":"OK","position":5,"quantity_value":null,"raw_text":"Guarnición especial:  opcional","unit_normalized":"opcional","unit_raw":"opcional"},{"name":"Producto sin cantidad","parse_status":"OK","position":6,"quantity_value":null,"raw_text":"Producto sin cantidad","unit_normalized":null,"unit_raw":null}],"note":{"content":"<p style=\"white-space:pre-wrap\"><b>Calentar</b> <span style=\"font-size:18pt\">suavemente</span></p><ol><li style=\"white-space:pre-wrap\">Mezclar</li></ol>","content_format":"html","updated_at":"2026-12-10T19:27:55.503100+00:00"}},"c2b78dc263f44f29a6943b0e1a9268cc":{"core":{"created_at":"2026-12-10T19:27:55.494028+00:00","fingerprint":"41f74790a67f4645df01bdab610541600a845ccf3c7f8fb3d1aa6eac33167c19","kcal":null,"meal_type":"CENA","name":"Tortilla 🥚","name_key":"tortilla 🥚","updated_at":"2026-12-10T19:27:55.494028+00:00"},"export_id":3,"ingredients":[{"name":"Pechuga de pollo","parse_status":"OK","position":1,"quantity_value":"250","raw_text":"Pechuga de pollo: 250 g","unit_normalized":"g","unit_raw":"g"},{"name":"Tomate cherry","parse_status":"OK","position":2,"quantity_value":"14","raw_text":"Tomate cherry: 14 unidad","unit_normalized":"unidad","unit_raw":"unidad"},{"name":"Aceite de oliva virgen extra","parse_status":"OK","position":3,"quantity_value":"10","raw_text":"Aceite de oliva virgen extra: 10 ml","unit_normalized":"ml","unit_raw":"ml"},{"name":"Orégano","parse_status":"OK","position":4,"quantity_value":null,"raw_text":"Orégano:  al gusto","unit_normalized":"al gusto","unit_raw":"al gusto"},{"name":"Guarnición especial","parse_status":"OK","position":5,"quantity_value":null,"raw_text":"Guarnición especial:  opcional","unit_normalized":"opcional","unit_raw":"opcional"},{"name":"Producto sin cantidad","parse_status":"OK","position":6,"quantity_value":null,"raw_text":"Producto sin cantidad","unit_normalized":null,"unit_raw":null}],"note":{"content":"<p style=\"white-space:pre-wrap\"><b>Calentar</b> <span style=\"font-size:18pt\">suavemente</span></p><ol><li style=\"white-space:pre-wrap\">Mezclar</li></ol>","content_format":"html","updated_at":"2026-12-10T19:27:55.494028+00:00"}},"c9f132688b4b4f86bf91a17b2354fbe1":{"core":{"created_at":"2026-12-10T19:27:55.491284+00:00","fingerprint":"ec872cfe298262a383c430d0e2b139c7a023d017a551aec006c04e2495b5bd1d","kcal":null,"meal_type":"COMIDA","name":"Pollo 🍗","name_key":"pollo 🍗","updated_at":"2026-12-10T19:27:55.491284+00:00"},"export_id":2,"ingredients":[{"name":"Pechuga de pollo","parse_status":"OK","position":1,"quantity_value":"250","raw_text":"Pechuga de pollo: 250 g","unit_normalized":"g","unit_raw":"g"},{"name":"Tomate cherry","parse_status":"OK","position":2,"quantity_value":"14","raw_text":"Tomate cherry: 14 unidad","unit_normalized":"unidad","unit_raw":"unidad"},{"name":"Aceite de oliva virgen extra","parse_status":"OK","position":3,"quantity_value":"10","raw_text":"Aceite de oliva virgen extra: 10 ml","unit_normalized":"ml","unit_raw":"ml"},{"name":"Orégano","parse_status":"OK","position":4,"quantity_value":null,"raw_text":"Orégano:  al gusto","unit_normalized":"al gusto","unit_raw":"al gusto"},{"name":"Guarnición especial","parse_status":"OK","position":5,"quantity_value":null,"raw_text":"Guarnición especial:  opcional","unit_normalized":"opcional","unit_raw":"opcional"},{"name":"Producto sin cantidad","parse_status":"OK","position":6,"quantity_value":null,"raw_text":"Producto sin cantidad","unit_normalized":null,"unit_raw":null}],"note":{"content":"<p style=\"white-space:pre-wrap\"><b>Calentar</b> <span style=\"font-size:18pt\">suavemente</span></p><ol><li style=\"white-space:pre-wrap\">Mezclar</li></ol>","content_format":"html","updated_at":"2026-12-10T19:27:55.491284+00:00"}}}},"parents":["0000000000000000000000000000000000000000000000000000000000000000"],"version":1}',X'785EED5ACB6EDC3614FD1541DBDA0D1F22450D5C03419216419B2645D355530C288AB285682455A3716A07F9842E8B02DD74D545BBED27F487FA09BD1CC5CEC8D1D5D0D1AE19C08B31C5393C3CA4EE997BC9D76153EA2A5CBC0ECFADCE6CEB3E99D6EACE664BDD858B9011268F293BA6E4394D162C5E08F1A960B148E827842C08098FC2335BD95677455D2DD7D666E122A1476163DBA2CE96DD656301655557DD7979099DD79D6EBB650603EC801315BE390A8B0A1E56C63D4813A652995899CB2CD25A2619D139612A9296449CC40EA8ACBBB5A34B160F1E7D7DDF7D7A1FF5282C6BF3D2712247616B4DB16563581AABCC30C9F328CA5902F8114F89A53A615219E3C800EAD3278F1FDE0957E4520A921995C54994984C694BAD617106D2F29CE40E97A274A982597D285D078BF14581BDF8524C5E9A207C590EAB65084F3213459473C509E73A135A4AA613996E650058942F066C929C725821954669942B99E609D5344E1917519E5ABA0566185FE6F6EA07EB0BB0185F14D84B5F8EF2A573F40558942F06ECA56F84F26573F40558942F06ECA5AF40F9F239FA022CCA1703F6D257A27CA339FA022CCA1703F6D23746F98A39FA022CCA1703F6D257A17CE51C7D0116E58B017BE99BA07C9D0B8EC533AFF80BB0285F0CD84B5FD48D67D9C5841BCF710B86BA319BE3C60E16551703F6D90D0C756336475E078BF29DA52FEAC67C8E1BB309374681BDF445DD98CF716336E1C628B0CFDBC6C6DC383E2614FE664433073BB21FA681BDF41D73E31E1633799F68C6C6DD781AD84BDF3137EE615193F7482ED8B81B4F037BE93BE6C63D2C66F25EFA8EBBF134B097BE636EDCC3A226EFA3EFB81B4F037BE93BE6C63DECAEC943FE7B936C7AE93BEEC6EF030FB2588F6C080DBF7456F89DC8DD305C1F75D1E04BE704DF89D88BE2FAEC5D3411A27312A1893C08C5F5D1164D83E89C3468220B42717DB44593203A27099AC881505C1F6DD11488CE498126322014D7475B3401A27312A089FC07C5F5D1164D7FE89CF46722FB4171F76B0BE5A77507F546578B2CAAB3D66685ADBA4563CDF9E64C07990D9ABA2CEBC54AAFB7954B7DA18B52A7A55DFEB8D155577497AE262A5C084DEBBAB4BA5A9EEB0BA85842D807A0F672F9B2A8A096197EF3DDFDAF9F3FFEFCF1A387D0755315AE507B16BE7903047ADFD9C2EF751E57EBAD5BC0F7A8F94689A492DDD47C73989F6D9BB6A8DCD8164AA88A65C408A8CF4A4D682E74A2489AA7A962144A9F318D23A922439298100BE5C04871E82063C2B338762BF9D2E8325C549BB23C0A575697D795E36D6DF728ACF4CA556E9FD8B6DC5CE9B70DCB97D629B6BA69DC34AE043C51B91ECC02D4B23F353594A30B10357205E8EB3503FDBE7F7D3DE8B35BEB07A337BA5DDB2594ABBB0D740D9F7EE9DAEA75E18AE0E102ECFF7A419717BADC6C4BDDDB656DF5AB65677F729ADD465D04D025387BBBA0CBAA6E57BA2CAE5CED1AD6B65FE6257CBF5FEAA31B76CFEB15CC3930E7B66D5D817D9A1A1BA1B68D7D3BCC06888B8046018C9DE96C94DAF051CFEF6DDB0EC9FBC6164012DE80BA2C2E747051B4706A108012AD5BCC69CE7C8CF32D35A70680299060558ED27FD7DC5387FF77683F6DFFF9F34C57F55E8AB0796EAF78BF957764BD065B04812E83B30D848A514AB71FF6C46E5A77E87DB1D16D5598E29FBF41CA35849902DEA17D6A0A0FAA63C040BB6E0CECEFED18DBDD38D8A3B71FF6B46F5A77683F6BEB6C63BA3A581755605CE0EB37D7F42E901EBC31E4F7D8F68BF3EE9572FFBFF901C24CEDCEA55C58AC3A88B830819326587797A5FDEC45F8EA1CF6F0F1BAD1C62E9AD61EBF6A75F3223C3D494F1FE8127AEBF6E45E7A1A9C408FEAE64B39201DAFE13D5E50D574D07DBD8190BE82EEF6E49EEB797A72AF393DA9CBD393B2D837D4137B654A374C59C0D7E03BA0DA5BAACBDC050CC7F8BCEB37F5DD622104C3BD767C27BF50B1A00AF10B621821248B731DA79613B00993102D73688923A698E2C6C49464291CF1E4225549A2B816313546B86335970DA07ED1D72D6E1CE3DFDF7FFE2578565C5D69D86A6B38A71C7AC7F671337CBC5FB9DDB90D5D0442FFC145B6FE767091EBDF0F071779674F0717F9BFB9C8201642304C68AE04A52C1579126596A998D0983192106152454D6FAF9E5987209C1282B808E5466AC1459E1AAEB484AB063485CB0042448AA828E75C6A29245808F489151124E19922368D0823CAA6AE4A83B9C8C3EFBE7AF0E8DB772EF2852E4BDBE975007EF1D7D041CE6E3DDAEB1E83390DDD037E9B1DDCE3E01E871C047E3F1C72908F200719C64208867BAFE6DDC53DA204423D96834414728DD8A51D711EC9486439A169A653498988A82444AB4818937313E72A4F7946E11EA2D586732A63B3BDFCE657B37A0E15A6A22C3578C71FBF0DBDA3BBF568AF770C6634F40EA8921CBCE3E01D07EF3878C7C752BFDA89EEEEE863EF01CDDDBC83C27573ECBCC3A89899DCB24431B8D30C379C0DDC4ACF886529E5898935613C83B4470B41B53584484322CBA244A422CDA82B76FAD6AF9EB913239776FC3AB48EED49D275BB876FECCC66E81B702270F08D836F1C7CE3E01B1F8B6FECC6423834FF0F6A8E495F');
CREATE TABLE recipe_ingredients (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
                        position INTEGER NOT NULL,
                        raw_text TEXT NOT NULL,
                        name TEXT NOT NULL,
                        quantity_value TEXT NULL,
                        unit_raw TEXT NULL,
                        unit_normalized TEXT NULL,
                        parse_status TEXT NOT NULL,
                        UNIQUE(recipe_id, position)
                    );
INSERT INTO "recipe_ingredients" VALUES(1,1,1,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(2,1,2,'Tomate cherry: 14 unidad','Tomate cherry','14','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(3,1,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(4,1,4,'Orégano:  al gusto','Orégano',NULL,'al gusto','al gusto','OK');
INSERT INTO "recipe_ingredients" VALUES(5,1,5,'Guarnición especial:  opcional','Guarnición especial',NULL,'opcional','opcional','OK');
INSERT INTO "recipe_ingredients" VALUES(6,1,6,'Producto sin cantidad','Producto sin cantidad',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(7,2,1,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(8,2,2,'Tomate cherry: 14 unidad','Tomate cherry','14','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(9,2,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(10,2,4,'Orégano:  al gusto','Orégano',NULL,'al gusto','al gusto','OK');
INSERT INTO "recipe_ingredients" VALUES(11,2,5,'Guarnición especial:  opcional','Guarnición especial',NULL,'opcional','opcional','OK');
INSERT INTO "recipe_ingredients" VALUES(12,2,6,'Producto sin cantidad','Producto sin cantidad',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(13,3,1,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(14,3,2,'Tomate cherry: 14 unidad','Tomate cherry','14','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(15,3,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(16,3,4,'Orégano:  al gusto','Orégano',NULL,'al gusto','al gusto','OK');
INSERT INTO "recipe_ingredients" VALUES(17,3,5,'Guarnición especial:  opcional','Guarnición especial',NULL,'opcional','opcional','OK');
INSERT INTO "recipe_ingredients" VALUES(18,3,6,'Producto sin cantidad','Producto sin cantidad',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(19,4,1,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(20,4,2,'Tomate cherry: 14 unidad','Tomate cherry','14','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(21,4,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(22,4,4,'Orégano:  al gusto','Orégano',NULL,'al gusto','al gusto','OK');
INSERT INTO "recipe_ingredients" VALUES(23,4,5,'Guarnición especial:  opcional','Guarnición especial',NULL,'opcional','opcional','OK');
INSERT INTO "recipe_ingredients" VALUES(24,4,6,'Producto sin cantidad','Producto sin cantidad',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(25,5,1,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(26,5,2,'Tomate cherry: 14 unidad','Tomate cherry','14','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(27,5,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(28,5,4,'Orégano:  al gusto','Orégano',NULL,'al gusto','al gusto','OK');
INSERT INTO "recipe_ingredients" VALUES(29,5,5,'Guarnición especial:  opcional','Guarnición especial',NULL,'opcional','opcional','OK');
INSERT INTO "recipe_ingredients" VALUES(30,5,6,'Producto sin cantidad','Producto sin cantidad',NULL,NULL,NULL,'OK');
CREATE TABLE recipe_notes (
                recipe_id INTEGER PRIMARY KEY REFERENCES recipes(id) ON DELETE CASCADE,
                content TEXT NOT NULL, content_format TEXT NOT NULL DEFAULT 'plain', updated_at TEXT NOT NULL);
INSERT INTO "recipe_notes" VALUES(1,'<p style="white-space:pre-wrap"><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li style="white-space:pre-wrap">Mezclar</li></ol>','html','2026-12-10T19:27:55.496162+00:00');
INSERT INTO "recipe_notes" VALUES(2,'<p style="white-space:pre-wrap"><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li style="white-space:pre-wrap">Mezclar</li></ol>','html','2026-12-10T19:27:55.487518+00:00');
INSERT INTO "recipe_notes" VALUES(3,'<p style="white-space:pre-wrap"><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li style="white-space:pre-wrap">Mezclar</li></ol>','html','2026-12-10T19:27:55.503100+00:00');
INSERT INTO "recipe_notes" VALUES(4,'<p style="white-space:pre-wrap"><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li style="white-space:pre-wrap">Mezclar</li></ol>','html','2026-12-10T19:27:55.494028+00:00');
INSERT INTO "recipe_notes" VALUES(5,'<p style="white-space:pre-wrap"><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li style="white-space:pre-wrap">Mezclar</li></ol>','html','2026-12-10T19:27:55.491284+00:00');
CREATE TABLE "recipes" (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA','DULCES')),
                name TEXT NOT NULL, name_key TEXT NOT NULL, kcal REAL NULL,
                fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(meal_type,name_key));
INSERT INTO "recipes" VALUES(1,'CENA','Merluza','merluza',NULL,'e9a682d0c56e06a01f5a980bfbb8213f07174684c09700e0334839806703d777','2026-12-10T19:27:55.496162+00:00','2026-12-10T19:27:55.496162+00:00');
INSERT INTO "recipes" VALUES(2,'COMIDA','🍕 Pizza casera','🍕 pizza casera',NULL,'0c2000d7fa7be30fbbc90a6fd7f7428283cc710db6bff5b89983a571cc59cd81','2026-12-10T19:27:55.487518+00:00','2026-12-10T19:27:55.487518+00:00');
INSERT INTO "recipes" VALUES(3,'DULCES','Galletas 🍪','galletas 🍪',NULL,'13c6a535fbc38a64131b7b25548084f336a6566bf5357805093d80eb40208eb2','2026-12-10T19:27:55.503100+00:00','2026-12-10T19:27:55.503100+00:00');
INSERT INTO "recipes" VALUES(4,'CENA','Tortilla 🥚','tortilla 🥚',NULL,'41f74790a67f4645df01bdab610541600a845ccf3c7f8fb3d1aa6eac33167c19','2026-12-10T19:27:55.494028+00:00','2026-12-10T19:27:55.494028+00:00');
INSERT INTO "recipes" VALUES(5,'COMIDA','Pollo 🍗','pollo 🍗',NULL,'ec872cfe298262a383c430d0e2b139c7a023d017a551aec006c04e2495b5bd1d','2026-12-10T19:27:55.491284+00:00','2026-12-10T19:27:55.491284+00:00');
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
INSERT INTO "schema_migrations" VALUES(1,'2026-12-10T19:27:55.459459+00:00');
INSERT INTO "schema_migrations" VALUES(2,'2026-12-10T19:27:55.463428+00:00');
INSERT INTO "schema_migrations" VALUES(3,'2026-12-10T19:27:55.471530+00:00');
INSERT INTO "schema_migrations" VALUES(4,'2026-12-10T19:27:55.475157+00:00');
INSERT INTO "schema_migrations" VALUES(5,'2026-12-10T19:27:55.478730+00:00');
INSERT INTO "schema_migrations" VALUES(6,'2026-12-10T19:27:55.481364+00:00');
CREATE INDEX idx_active_plan_pantry_plan ON active_plan_pantry(plan_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('recipes',5);
INSERT INTO "sqlite_sequence" VALUES('active_weekly_plan_slots',60);
INSERT INTO "sqlite_sequence" VALUES('recipe_ingredients',30);
COMMIT;
