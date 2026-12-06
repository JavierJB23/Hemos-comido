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
INSERT INTO "active_plan_pantry" VALUES(1,'pantry:ACEITE','PANTRY',NULL,1,NULL);
CREATE TABLE active_weekly_plan (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        start_date TEXT NOT NULL,
                        generation_seed INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
INSERT INTO "active_weekly_plan" VALUES(1,'2026-08-31',4321,'2026-12-06T14:05:07.294030+00:00','2026-12-06T14:05:07.294030+00:00');
CREATE TABLE active_weekly_plan_slots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                        day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 6),
                        slot_date TEXT NOT NULL,
                        meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT,
                        UNIQUE(plan_id, slot_date, meal_type),
                        UNIQUE(plan_id, day_index, meal_type)
                    );
INSERT INTO "active_weekly_plan_slots" VALUES(1,1,0,'2026-08-31','COMIDA',4);
INSERT INTO "active_weekly_plan_slots" VALUES(2,1,0,'2026-08-31','CENA',16);
INSERT INTO "active_weekly_plan_slots" VALUES(3,1,1,'2026-09-01','COMIDA',22);
INSERT INTO "active_weekly_plan_slots" VALUES(4,1,1,'2026-09-01','CENA',17);
INSERT INTO "active_weekly_plan_slots" VALUES(5,1,2,'2026-09-02','COMIDA',23);
INSERT INTO "active_weekly_plan_slots" VALUES(6,1,2,'2026-09-02','CENA',31);
INSERT INTO "active_weekly_plan_slots" VALUES(7,1,3,'2026-09-03','COMIDA',24);
INSERT INTO "active_weekly_plan_slots" VALUES(8,1,3,'2026-09-03','CENA',32);
INSERT INTO "active_weekly_plan_slots" VALUES(9,1,4,'2026-09-04','COMIDA',25);
INSERT INTO "active_weekly_plan_slots" VALUES(10,1,4,'2026-09-04','CENA',33);
INSERT INTO "active_weekly_plan_slots" VALUES(11,1,5,'2026-09-05','COMIDA',26);
INSERT INTO "active_weekly_plan_slots" VALUES(12,1,5,'2026-09-05','CENA',34);
INSERT INTO "active_weekly_plan_slots" VALUES(13,1,6,'2026-09-06','COMIDA',27);
INSERT INTO "active_weekly_plan_slots" VALUES(14,1,6,'2026-09-06','CENA',35);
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
INSERT INTO "recipe_ingredients" VALUES(1,1,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(2,1,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(3,1,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(4,1,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(5,1,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(6,2,1,'Pechuga de pollo: 300 g','Pechuga de pollo','300','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(7,2,2,'Guisantes cocidos: 175 g','Guisantes cocidos','175','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(8,2,3,'Bacon: 60 g','Bacon','60','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(9,2,4,'Cebolla: 1 unidad','Cebolla','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(10,2,5,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(11,3,1,'Salmorejo: 325 ml','Salmorejo','325','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(12,3,2,'Pechuga de pollo: 325 g','Pechuga de pollo','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(13,3,3,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(14,4,1,'Bacalao: 325 g','Bacalao','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(15,4,2,'Patatas: 2 unidades','Patatas','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(16,4,3,'Queso parmesano: 65 g','Queso parmesano','65','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(17,4,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(18,5,1,'Huevo entero: 4 unidades','Huevo entero','4','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(19,5,2,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(20,5,3,'Patatas: 2 unidades','Patatas','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(21,5,4,'Zanahoria: 2 unidades','Zanahoria','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(22,5,5,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(23,6,1,'Salmón: 400 g','Salmón','400','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(24,6,2,'Boniato: 150 g','Boniato','150','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(25,6,3,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(26,7,1,'Ternera magra: 350 g','Ternera magra','350','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(27,7,2,'Patatas: 2 unidades','Patatas','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(28,7,3,'Aceite de oliva virgen extra: 25 ml','Aceite de oliva virgen extra','25','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(29,8,1,'Merluza: 325 g','Merluza','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(30,8,2,'Garbanzos en conserva: 200 g','Garbanzos en conserva','200','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(31,8,3,'Tomate: 2 unidades','Tomate','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(32,8,4,'Aceite de oliva virgen extra: 30 ml','Aceite de oliva virgen extra','30','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(33,9,1,'Sepia: 350 g','Sepia','350','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(34,9,2,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(35,9,3,'Cebolla: 0,5 unidades','Cebolla','0.5','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(36,9,4,'Aceite de oliva virgen extra: 30 ml','Aceite de oliva virgen extra','30','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(37,10,1,'Sepia: 300 g','Sepia','300','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(38,10,2,'Edamame: 350 g','Edamame','350','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(39,10,3,'Agua 500 ml','Agua','500','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(40,10,4,'Aceite de oliva virgen extra: 20 ml','Aceite de oliva virgen extra','20','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(41,11,1,'Pasta de lentejas: 75 g','Pasta de lentejas','75','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(42,11,2,'Lomo de cerdo magro: 325 g','Lomo de cerdo magro','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(43,11,3,'Calabacín: 0,5 unidades','Calabacín','0.5','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(44,11,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(45,12,1,'Pasta de lentejas: 65 g','Pasta de lentejas','65','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(46,12,2,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(47,12,3,'Tomate cherry: 210 g','Tomate cherry','210','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(48,12,4,'Aceite de oliva virgen extra: 20 ml','Aceite de oliva virgen extra','20','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(49,13,1,'Salmón: 240 g','Salmón','240','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(50,13,2,'Calabacín: 1 unidad','Calabacín','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(51,13,3,'Zanahoria: 1 unidad','Zanahoria','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(52,13,4,'Yogur proteico: 180 g','Yogur proteico','180','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(53,13,5,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(54,14,1,'Gazpacho: 500 g','Gazpacho','500','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(55,14,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(56,14,3,'Claras de huevo: 360g','Claras de huevo','360','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(57,14,4,'Calabacín: 2 unidades','Calabacín','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(58,15,1,'Repollo: 225 g','Repollo','225','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(59,15,2,'Caldo de pollo: 300 ml','Caldo de pollo','300','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(60,15,3,'Pechuga de pollo: 250 g','Pechuga de pollo','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(61,15,4,'Champiñones: 250 g','Champiñones','250','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(62,15,5,'Apio: 150 g','Apio','150','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(63,15,6,'Cebolla 1,5 unidades','Cebolla','1.5','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(64,15,7,'Aceite de oliva virgen extra: 20 ml','Aceite de oliva virgen extra','20','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(65,16,1,'Calamares: 350 g','Calamares','350','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(66,16,2,'Patatas: 1,5 unidades','Patatas','1.5','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(67,16,3,'Calabacín: 1 unidad','Calabacín','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(68,16,4,'Aceite de oliva virgen extra: 20 ml','Aceite de oliva virgen extra','20','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(69,17,1,'Alubias en conserva: 200 g','Alubias en conserva','200','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(70,17,2,'Queso fresco burgos 0%: 120 g','Queso fresco burgos 0%','120','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(71,17,3,'Huevo entero: 2 unidades','Huevo entero','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(72,17,4,'Claras de huevo: 7 unidades','Claras de huevo','7','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(73,17,5,'Judías verdes: 230 g','Judías verdes','230','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(74,17,6,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(75,18,1,'Salmón: 320 g','Salmón','320','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(76,18,2,'Patatas: 1 unidad','Patatas','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(77,18,3,'Tomate: 2 unidades','Tomate','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(78,18,4,'Aceite de oliva virgen extra: 10 ml','Aceite de oliva virgen extra','10','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(79,19,1,'Sepia: 325 g','Sepia','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(80,19,2,'Tomate: 2 unidades','Tomate','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(81,19,3,'Pepino: 1 unidad','Pepino','1','unidad','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(82,19,4,'Queso fresco burgos 0%: 240 g','Queso fresco burgos 0%','240','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(83,19,5,'Aceite de oliva virgen extra: 25 ml','Aceite de oliva virgen extra','25','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(84,19,6,'Ajo: 2 unidades','Ajo','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(85,20,1,'Merluza: 325 g','Merluza','325','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(86,20,2,'Garbanzos en conserva: 150 g','Garbanzos en conserva','150','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(87,20,3,'Tomate: 2 unidades','Tomate','2','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(88,20,4,'Aceite de oliva virgen extra: 20 ml','Aceite de oliva virgen extra','20','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(89,21,1,'Pan ezequiel: 1 rebanada','Pan ezequiel','1','rebanada','rebanada','OK');
INSERT INTO "recipe_ingredients" VALUES(90,21,2,'Sardina: 6 unidades','Sardina','6','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(91,21,3,'Pimiento (rojo, amarillo o verde) 150 g','Pimiento (rojo, amarillo o verde)','150','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(92,22,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(93,22,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(94,22,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(95,22,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(96,22,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(97,23,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(98,23,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(99,23,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(100,23,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(101,23,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(102,24,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(103,24,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(104,24,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(105,24,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(106,24,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(107,25,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(108,25,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(109,25,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(110,25,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(111,25,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(112,26,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(113,26,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(114,26,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(115,26,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(116,26,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(117,27,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(118,27,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(119,27,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(120,27,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(121,27,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(122,28,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(123,28,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(124,28,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(125,28,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(126,28,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(127,29,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(128,29,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(129,29,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(130,29,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(131,29,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(132,30,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(133,30,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(134,30,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(135,30,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(136,30,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(137,31,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(138,31,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(139,31,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(140,31,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(141,31,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(142,32,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(143,32,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(144,32,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(145,32,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(146,32,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(147,33,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(148,33,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(149,33,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(150,33,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(151,33,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(152,34,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(153,34,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(154,34,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(155,34,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(156,34,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(157,35,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(158,35,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(159,35,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(160,35,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(161,35,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(162,36,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(163,36,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(164,36,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(165,36,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(166,36,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(167,37,1,'Garbanzos en conserva: 275 g','Garbanzos en conserva','275','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(168,37,2,'Huevo entero: 3 unidades','Huevo entero','3','unidades','unidad','OK');
INSERT INTO "recipe_ingredients" VALUES(169,37,3,'Claras de huevo: 270 g','Claras de huevo','270','g','g','OK');
INSERT INTO "recipe_ingredients" VALUES(170,37,4,'Aceite de oliva virgen extra: 15 ml','Aceite de oliva virgen extra','15','ml','ml','OK');
INSERT INTO "recipe_ingredients" VALUES(171,37,5,'Queso de untar light: 45 g','Queso de untar light','45','g','g','OK');
CREATE TABLE recipes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                        name TEXT NOT NULL,
                        name_key TEXT NOT NULL,
                        kcal REAL NOT NULL,
                        fingerprint TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        UNIQUE(meal_type, name_key)
                    );
INSERT INTO "recipes" VALUES(1,'COMIDA','Revuelto de garbanzos con queso','revuelto de garbanzos con queso',495.0,'fbfe45fcf0f181dcf9ee2ce42ccc3e8cf2d9ca1cae4dcb91b0ceb77a7dde89b6','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(2,'COMIDA','Salteado de pollo con guisantes, bacon y cebolla','salteado de pollo con guisantes, bacon y cebolla',487.0,'24a39a08d0d22d4ecd3861b19feff8fe1b3c96d7ea483f7e9e0007ebe491ea2f','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(3,'COMIDA','Salmorejo con tiras de pollo','salmorejo con tiras de pollo',470.0,'fe935cc21026154b9388feda6d39494b71669cbc2f8918c7aef8cd0f8c664fe5','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(4,'COMIDA','Bacalao con puré de patatas','bacalao con puré de patatas',474.0,'529991d3dbacabdff043252bdd723745d8f5d22f30e4b4f384ffe2d421187445','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(5,'COMIDA','Tortilla francesa con patatas y zanahorias','tortilla francesa con patatas y zanahorias',473.0,'9b07b6ae970950de285a05df4f8e83a6d582d8704b4952a5d4bab3b45cea4498','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(6,'COMIDA','Salmón con boniato y vegetales','salmón con boniato y vegetales',480.0,'2718107b4a0999c01e4edc6c7e3136d4c4659e08792977c1bfc64253700d3f43','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(7,'COMIDA','Ternera con patatas y vegetales','ternera con patatas y vegetales',480.0,'d687aa9115dc9cf7e4997da45986a16fa885ed250b6df6973a519c5c91206679','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(8,'COMIDA','Merluza con garbanzos y tomate asado','merluza con garbanzos y tomate asado',476.0,'ec9e3c84605e445c44039e92241b065a9a352ed9f8b6a33b92975e269b31b8a1','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(9,'COMIDA','Sepia a la plancha con garbanzos especiados','sepia a la plancha con garbanzos especiados',493.0,'c8df41360a6f51fc376a6bdab60e802a097576a31911e5d8d44cf5331673b425','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(10,'COMIDA','Sepia al vapor con edamame y vinagreta ligera de cilantro','sepia al vapor con edamame y vinagreta ligera de cilantro',497.0,'101899eac6d9c097543644fe52a0909df530f1ded69278bde39bb2fe027d0ec0','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(11,'COMIDA','Pasta de lentejas con lomo de cerdo al romero y calabacín','pasta de lentejas con lomo de cerdo al romero y calabacín',483.0,'04d9315545f93ce56d6dd3c41355e3484a4d3134d15fc2b956ee432dbc694cfd','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(12,'CENA','Salteado de pollo con pasta de lentejas y tomate','salteado de pollo con pasta de lentejas y tomate',372.0,'39664d9efd6eac535c7bbdcc58f5d87c7f2998c9515aa504c8b236612ec45e39','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(13,'CENA','Salmón con vegetales y salsa de yogur','salmón con vegetales y salsa de yogur',395.0,'c4c0234183982a2e47e38e37d0d3b32b5ab90ac47bd129c45c2cd15d04c402e6','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(14,'CENA','Gazpacho con revuelto de calabacín','gazpacho con revuelto de calabacín',407.0,'6b3ec87190dc0bca580cc4af767a71d2592203860cb3d4785c4499cf080310a8','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(15,'CENA','Sopa de pollo con fideos de repollo','sopa de pollo con fideos de repollo',400.0,'eb80befefab8bda4c749e6e9f3ded1f61b3742577c09e5be6d20c27902027964','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(16,'CENA','Calamares con patatas y calabacín','calamares con patatas y calabacín',377.0,'e5733a5ec336bfd692e299f4a4b422a62c1db520517be8f2c6becd3d8d1f2798','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(17,'CENA','Ensalada de alubias con queso y revuelto de judías verdes','ensalada de alubias con queso y revuelto de judías verdes',368.0,'2c31dfef33ecf7a337c8fbaa376a0118f8961843087dcf1718213a9a5dadb09f','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(18,'CENA','Salmón a la plancha con chip de patatas y tomate','salmón a la plancha con chip de patatas y tomate',397.0,'ed448012e782f3be9307b570f6fc67b943363540c018882327977087ec52c657','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(19,'CENA','Sepia a la plancha con ajo, perejíl acompañado de ensalada','sepia a la plancha con ajo, perejíl acompañado de ensalada',380.0,'e94bccc156029910cf3942b543b20e65b70c52623d5f7f61ca1cf29d2967e250','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(20,'CENA','Merluza con garbanzos y tomate asado','merluza con garbanzos y tomate asado',378.0,'8e3af6f72ff82c16b9ec5650ac1b02df8eed8508113b812a409317d7a9fb4fa5','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(21,'CENA','Sándwich crujiente de sardina asada y pimiento ahumado','sándwich crujiente de sardina asada y pimiento ahumado',393.0,'19c5bb55767374465089a6faf8d93b606cf95c392b4000c98953929dd1ae641d','2026-12-06T14:05:07.288538+00:00','2026-12-06T14:05:07.288538+00:00');
INSERT INTO "recipes" VALUES(22,'COMIDA','Ensayo legado COMIDA 0','ensayo legado comida 0',495.0,'788615937b09c02d2915531271e882b982b60f71d729a8af9d2f0f9cb33124a6','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(23,'COMIDA','Ensayo legado COMIDA 1','ensayo legado comida 1',495.0,'50bda3ea6a7435f627369b4a2e0913819d7feb0c2e9ca6670524e564921a81ac','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(24,'COMIDA','Ensayo legado COMIDA 2','ensayo legado comida 2',495.0,'effd640a20b306f493562c38c9695ac30bfc5ab13fb1ec8c1fe8058113e8824b','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(25,'COMIDA','Ensayo legado COMIDA 3','ensayo legado comida 3',495.0,'c0143982a8429cccf65b4575a4b1e98fad3eacfceaa74874c150b8cdc801c7ee','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(26,'COMIDA','Ensayo legado COMIDA 4','ensayo legado comida 4',495.0,'9696999efc9a073e6c6c202f8d963c20c26ebd57bce540e86b35a1a2fe079136','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(27,'COMIDA','Ensayo legado COMIDA 5','ensayo legado comida 5',495.0,'5ae404ffecaf2ce5d7cc6f58345322950a996a8d890daa9cb7800fa34f20f06b','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(28,'COMIDA','Ensayo legado COMIDA 6','ensayo legado comida 6',495.0,'fe6c08b9ea84866170d69cbc28bf0b52aeb74adb6a909e0a55fdb4c5aa04ff31','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(29,'COMIDA','Ensayo legado COMIDA 7','ensayo legado comida 7',495.0,'e457acc0bc029b78245b9a5319818c1d98631c1e8bc4bff1605e099a80d9593d','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(30,'COMIDA','Ensayo legado COMIDA 8','ensayo legado comida 8',495.0,'b771a744ed374f6d5e737976aa11f84ec49cffc3b606acab0501af07fe80abba','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(31,'CENA','Ensayo legado CENA 0','ensayo legado cena 0',495.0,'3e473bcd7323a393d2586004f99fd49b1fb61e6b194d800438dc1b90b02706a5','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(32,'CENA','Ensayo legado CENA 1','ensayo legado cena 1',495.0,'77ffbeee43e816921aff27476c7cdc533487eca727a52025721c4a677b70ccc7','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(33,'CENA','Ensayo legado CENA 2','ensayo legado cena 2',495.0,'e3c345e4d207f9ffff085fe60314f318fad7f4faec7c50b56e23b2aa39d3f423','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(34,'CENA','Ensayo legado CENA 3','ensayo legado cena 3',495.0,'d138aedf70e0b365a3b64de943e7372dfe2a4b0d8c46f9fff7d4eff80bbc35a0','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(35,'CENA','Ensayo legado CENA 4','ensayo legado cena 4',495.0,'3170da113bba6294f1fee5e3053440e8de833bfd3866288bad5b71d44a7bf84a','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(36,'CENA','Ensayo legado CENA 5','ensayo legado cena 5',495.0,'dd6d9f7cad996d2888341a61dcb3d0106fbf1f336cf38fec73873866c845f0c1','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
INSERT INTO "recipes" VALUES(37,'CENA','Ensayo legado CENA 6','ensayo legado cena 6',495.0,'2861c55c80f63bd165fcd6fe7fad9a32facfffe7ead95f3b98fbaa0711a01090','2026-12-06T14:05:07.291481+00:00','2026-12-06T14:05:07.291481+00:00');
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
INSERT INTO "schema_migrations" VALUES(1,'2026-12-06T14:05:07.271110+00:00');
INSERT INTO "schema_migrations" VALUES(2,'2026-12-06T14:05:07.275231+00:00');
INSERT INTO "schema_migrations" VALUES(3,'2026-12-06T14:05:07.281524+00:00');
CREATE INDEX idx_active_plan_pantry_plan ON active_plan_pantry(plan_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('recipes',37);
INSERT INTO "sqlite_sequence" VALUES('recipe_ingredients',171);
INSERT INTO "sqlite_sequence" VALUES('active_weekly_plan_slots',14);
COMMIT;
