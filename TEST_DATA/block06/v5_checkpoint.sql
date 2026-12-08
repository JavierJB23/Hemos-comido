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
INSERT INTO "active_plan_pantry" VALUES(1,'ingredient:huevos:count','QUANTIFIED','3.25',0,'unidades');
INSERT INTO "active_plan_pantry" VALUES(1,'pantry:ACEITE','PANTRY',NULL,1,NULL);
CREATE TABLE active_weekly_plan (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        start_date TEXT NOT NULL,
                        generation_seed INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
INSERT INTO "active_weekly_plan" VALUES(1,'2026-12-08',123,'2026-12-08T19:46:41.576565+00:00','2026-12-08T19:46:41.583032+00:00');
CREATE TABLE active_weekly_plan_slots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                        day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 6),
                        slot_date TEXT NOT NULL,
                        meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT, is_locked INTEGER NOT NULL DEFAULT 0 CHECK(is_locked IN (0,1)),
                        UNIQUE(plan_id, slot_date, meal_type),
                        UNIQUE(plan_id, day_index, meal_type)
                    );
INSERT INTO "active_weekly_plan_slots" VALUES(1,1,0,'2026-12-08','COMIDA',1,1);
INSERT INTO "active_weekly_plan_slots" VALUES(2,1,0,'2026-12-08','CENA',11,1);
INSERT INTO "active_weekly_plan_slots" VALUES(3,1,1,'2026-12-09','COMIDA',2,0);
INSERT INTO "active_weekly_plan_slots" VALUES(4,1,1,'2026-12-09','CENA',12,0);
INSERT INTO "active_weekly_plan_slots" VALUES(5,1,2,'2026-12-10','COMIDA',3,0);
INSERT INTO "active_weekly_plan_slots" VALUES(6,1,2,'2026-12-10','CENA',13,0);
INSERT INTO "active_weekly_plan_slots" VALUES(7,1,3,'2026-12-11','COMIDA',4,0);
INSERT INTO "active_weekly_plan_slots" VALUES(8,1,3,'2026-12-11','CENA',14,0);
INSERT INTO "active_weekly_plan_slots" VALUES(9,1,4,'2026-12-12','COMIDA',5,0);
INSERT INTO "active_weekly_plan_slots" VALUES(10,1,4,'2026-12-12','CENA',15,0);
INSERT INTO "active_weekly_plan_slots" VALUES(11,1,5,'2026-12-13','COMIDA',6,0);
INSERT INTO "active_weekly_plan_slots" VALUES(12,1,5,'2026-12-13','CENA',16,0);
INSERT INTO "active_weekly_plan_slots" VALUES(13,1,6,'2026-12-14','COMIDA',7,0);
INSERT INTO "active_weekly_plan_slots" VALUES(14,1,6,'2026-12-14','CENA',17,0);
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
INSERT INTO "recipe_ingredients" VALUES(1,1,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(2,1,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(3,1,3,'Ingrediente COMIDA 0: 2.5 g','Ingrediente COMIDA 0','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(4,1,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(5,2,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(6,2,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(7,2,3,'Ingrediente COMIDA 1: 2.5 g','Ingrediente COMIDA 1','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(8,2,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(9,3,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(10,3,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(11,3,3,'Ingrediente COMIDA 2: 2.5 g','Ingrediente COMIDA 2','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(12,3,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(13,4,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(14,4,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(15,4,3,'Ingrediente COMIDA 3: 2.5 g','Ingrediente COMIDA 3','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(16,4,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(17,5,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(18,5,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(19,5,3,'Ingrediente COMIDA 4: 2.5 g','Ingrediente COMIDA 4','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(20,5,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(21,6,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(22,6,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(23,6,3,'Ingrediente COMIDA 5: 2.5 g','Ingrediente COMIDA 5','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(24,6,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(25,7,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(26,7,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(27,7,3,'Ingrediente COMIDA 6: 2.5 g','Ingrediente COMIDA 6','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(28,7,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(29,8,1,'Huevos: 0.5 unidades','Huevos','0.5','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(30,8,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(31,8,3,'Ingrediente COMIDA 7: 2.5 g','Ingrediente COMIDA 7','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(32,8,4,'Tomate: 0.5 kg','Tomate','0.5','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(33,8,5,'Curry: al gusto ','Curry',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(34,8,6,'Tomate: 2 unidades','Tomate','2','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(35,9,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(36,9,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(37,9,3,'Ingrediente COMIDA 8: 2.5 g','Ingrediente COMIDA 8','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(38,9,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(39,10,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(40,10,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(41,10,3,'Ingrediente COMIDA 9: 2.5 g','Ingrediente COMIDA 9','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(42,10,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(43,11,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(44,11,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(45,11,3,'Ingrediente CENA 0: 2.5 g','Ingrediente CENA 0','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(46,11,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(47,12,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(48,12,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(49,12,3,'Ingrediente CENA 1: 2.5 g','Ingrediente CENA 1','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(50,12,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(51,13,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(52,13,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(53,13,3,'Ingrediente CENA 2: 2.5 g','Ingrediente CENA 2','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(54,13,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(55,14,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(56,14,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(57,14,3,'Ingrediente CENA 3: 2.5 g','Ingrediente CENA 3','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(58,14,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(59,15,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(60,15,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(61,15,3,'Ingrediente CENA 4: 2.5 g','Ingrediente CENA 4','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(62,15,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(63,16,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(64,16,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(65,16,3,'Ingrediente CENA 5: 2.5 g','Ingrediente CENA 5','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(66,16,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(67,17,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(68,17,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(69,17,3,'Ingrediente CENA 6: 2.5 g','Ingrediente CENA 6','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(70,17,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(71,18,1,'Huevos: 0.5 unidades','Huevos','0.5','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(72,18,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(73,18,3,'Ingrediente CENA 7: 2.5 g','Ingrediente CENA 7','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(74,18,4,'Tomate: 0.5 kg','Tomate','0.5','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(75,18,5,'Curry: al gusto ','Curry',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(76,18,6,'Tomate: 2 unidades','Tomate','2','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(77,19,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(78,19,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(79,19,3,'Ingrediente CENA 8: 2.5 g','Ingrediente CENA 8','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(80,19,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(81,20,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(82,20,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(83,20,3,'Ingrediente CENA 9: 2.5 g','Ingrediente CENA 9','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(84,20,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
INSERT INTO "recipe_ingredients" VALUES(85,21,1,'Huevos: 1 unidades','Huevos','1','unidades','unidades','OK');
INSERT INTO "recipe_ingredients" VALUES(86,21,2,'Aceite: al gusto ','Aceite',NULL,NULL,NULL,'OK');
INSERT INTO "recipe_ingredients" VALUES(87,21,3,'Ingrediente DULCES 0: 2.5 g','Ingrediente DULCES 0','2.5','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(88,21,4,'Tomate: 1 kg','Tomate','1','kg','kg','OK');
CREATE TABLE recipe_notes (
                recipe_id INTEGER PRIMARY KEY REFERENCES recipes(id) ON DELETE CASCADE,
                content TEXT NOT NULL, content_format TEXT NOT NULL DEFAULT 'plain', updated_at TEXT NOT NULL);
INSERT INTO "recipe_notes" VALUES(1,'<p style="white-space:pre-wrap"><b>Nota ñ</b></p>','html','2026-12-08T19:46:41.585162+00:00');
CREATE TABLE "recipes" (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA','DULCES')),
                name TEXT NOT NULL, name_key TEXT NOT NULL, kcal REAL NULL,
                fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(meal_type,name_key));
INSERT INTO "recipes" VALUES(1,'COMIDA','COMIDA de prueba 0','comida de prueba 0',NULL,'fingerprint-COMIDA de prueba 0','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(2,'COMIDA','COMIDA de prueba 1','comida de prueba 1',350.0,'fingerprint-COMIDA de prueba 1','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(3,'COMIDA','COMIDA de prueba 2','comida de prueba 2',350.0,'fingerprint-COMIDA de prueba 2','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(4,'COMIDA','COMIDA de prueba 3','comida de prueba 3',350.0,'fingerprint-COMIDA de prueba 3','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(5,'COMIDA','COMIDA de prueba 4','comida de prueba 4',350.0,'fingerprint-COMIDA de prueba 4','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(6,'COMIDA','COMIDA de prueba 5','comida de prueba 5',350.0,'fingerprint-COMIDA de prueba 5','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(7,'COMIDA','COMIDA de prueba 6','comida de prueba 6',350.0,'fingerprint-COMIDA de prueba 6','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(8,'COMIDA','COMIDA de prueba 7','comida de prueba 7',350.0,'fingerprint-COMIDA de prueba 7','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(9,'COMIDA','COMIDA de prueba 8','comida de prueba 8',350.0,'fingerprint-COMIDA de prueba 8','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(10,'COMIDA','COMIDA de prueba 9','comida de prueba 9',350.0,'fingerprint-COMIDA de prueba 9','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(11,'CENA','CENA de prueba 0','cena de prueba 0',NULL,'fingerprint-CENA de prueba 0','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(12,'CENA','CENA de prueba 1','cena de prueba 1',350.0,'fingerprint-CENA de prueba 1','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(13,'CENA','CENA de prueba 2','cena de prueba 2',350.0,'fingerprint-CENA de prueba 2','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(14,'CENA','CENA de prueba 3','cena de prueba 3',350.0,'fingerprint-CENA de prueba 3','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(15,'CENA','CENA de prueba 4','cena de prueba 4',350.0,'fingerprint-CENA de prueba 4','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(16,'CENA','CENA de prueba 5','cena de prueba 5',350.0,'fingerprint-CENA de prueba 5','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(17,'CENA','CENA de prueba 6','cena de prueba 6',350.0,'fingerprint-CENA de prueba 6','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(18,'CENA','CENA de prueba 7','cena de prueba 7',350.0,'fingerprint-CENA de prueba 7','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(19,'CENA','CENA de prueba 8','cena de prueba 8',350.0,'fingerprint-CENA de prueba 8','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(20,'CENA','CENA de prueba 9','cena de prueba 9',350.0,'fingerprint-CENA de prueba 9','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
INSERT INTO "recipes" VALUES(21,'DULCES','DULCES de prueba 0','dulces de prueba 0',NULL,'fingerprint-DULCES de prueba 0','2026-12-08T19:46:41.571587+00:00','2026-12-08T19:46:41.571587+00:00');
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
INSERT INTO "schema_migrations" VALUES(1,'2026-12-08T19:46:41.552847+00:00');
INSERT INTO "schema_migrations" VALUES(2,'2026-12-08T19:46:41.557773+00:00');
INSERT INTO "schema_migrations" VALUES(3,'2026-12-08T19:46:41.562952+00:00');
INSERT INTO "schema_migrations" VALUES(4,'2026-12-08T19:46:41.566431+00:00');
INSERT INTO "schema_migrations" VALUES(5,'2026-12-08T19:46:41.569440+00:00');
CREATE INDEX idx_active_plan_pantry_plan ON active_plan_pantry(plan_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('recipes',21);
INSERT INTO "sqlite_sequence" VALUES('recipe_ingredients',88);
INSERT INTO "sqlite_sequence" VALUES('active_weekly_plan_slots',14);
COMMIT;
