# יומן התקדמות ופתרון תקלות — ChessMate (רובוט)

תיעוד תמציתי (משפט אחד לכל צעד) של אבני דרך, תקלות, ומה ששינינו כדי לפתור אותן.

| תאריך ושעה (IST) | סטטוס | תיאור (ובכישלונות: מה שינינו כדי שיצליח) |
|---|---|---|
| 2026-12-30 18:30 | כישלון ← הצלחה | הפעלת `gh auth status` נכשלה בגלל מחסור בזיכרון וירטואלי ב-Windows (`0x800705AF` / `cannot allocate memory`), ולאחר שהשתחרר זיכרון אומת החשבון `michalpek` בהצלחה. |
| 2026-12-30 18:42 | כישלון ← הצלחה | חיבור SSH ל-`pi@raspberrypi.local` נכשל כי `mDNS` ו-IPv6 לא ענו ולא היה DHCP/IPv4 על `eth0`, והצליח כשהרובוט הופיע ב-`fe80::5b6a:65:d0d4:4446%4` ואישרנו את ה-hostkey ב-`plink`. |
| 2026-12-30 18:47 | כישלון ← הצלחה | לא ניתן לפתוח את `/dev/video0` ישירות כי `usb_cam_node` בקונטיינר `armpi_pro` מחזיק אותו, ולכן עברנו לדגימה מ-`http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95` (`web_video_server`) וצולמה תמונת `640×480` נקייה. |
| 2026-12-30 18:48 | הצלחה / כשל חלקי | בדיקות `pytest tests/unit/test_vision.py` עברו על הרובוט (`8 passed in 1.57s`), אך `detect_board` נכשל על הצילום הראשוני כי 3 השורות הרחוקות של הלוח היו חתוכות בפריים. |
| 2026-12-30 18:49 | כשל חלקי ← מעקף | לא בוצע `git pull` ברובוט כי אין לו אינטרנט (`eth0` ללא gateway, `wlan0` במצב AP), ולכן הקבצים הועלו ישירות מהמחשב ל-GitHub (PR #7). |
| 2026-12-30 18:52 | כישלון | חיבור ה-SSH התנתק כל 45 שניות בדיוק כי `NetworkManager` על `eth0` המתין ל-DHCP (`ipv4.method: auto`) והפיל את הממשק ב-`ip-config-unavailable`; בנוסף זוהו 6 נפילות לינק פיזיות ב-`dmesg` והגדרות חיסכון בחשמל פעילות בכרטיס ה-Realtek ב-Windows (`EEE`, `Green Ethernet`, `Power Saving Mode`). |
| 2026-12-30 19:02 | הצלחה (תיקון) | הגדרנו IPv4 סטטי `192.168.137.2/24` בפרופיל `Wired connection 1` באמצעות `nmcli`, ומאז לולאת ה-45 שניות נעצרה וחיבור ה-SSH יציב לחלוטין. |
| 2026-12-30 19:02 | כישלון ← הצלחה | סריקת הזרוע הראשונה (`ID 3: 80→280`) לא הזיזה את התמונה כי שלחנו `duration=800` למרות ש-`RawIdPosDur.duration` הוא בשניות (`float64`), ואחרי ששינינו לבניית הודעה ישירה עם `duration=0.8` שניות הזרוע זזה בצורה חלקה (סוללה נמדדה על `6.51V` — נמוכה). |
| 2026-12-30 19:04 | הצלחה | כיוון עדין של `ID 3` (`140–170`) לכד את כל הלוח ב-`ID 3=140` (`tests/test_images/captures/2026-12-30_position_full.jpg`), ובוחן כיול נוספות הופעלו לשיפור נראות החיילים. |
| 2026-12-30 19:09 | הצלחה | סריקת תנוחות גבוהות מצאה את פוזיציית התצפית הטובה ביותר `(1=75, 2=500, 3=130, 4=790, 5=580, 6=500)` שבה כל 64 המשבצות וכל 32 הכלים (כולל החיילים) ברורים בלי חפיפת תפסנים (`2026-12-30_position_best.jpg`), והרובוט הוחנה בה ונשמר `scripts/frame_and_capture_board.py`. |
| 2026-12-30 19:13 | כישלון ← הצלחה | מיזוג PR #7 ל-`main` נכשל בניסיון הראשון (`HTTP 405`) כי GitHub טרם סיים לחשב mergeability אחרי הוספת `tests/test_images/position.jpg`, והצליח אחרי המתנה של 2 שניות (קומיט `d9e4527`). |
| 2026-12-30 19:16 | תכנון | נסקר קוד ה-Vision לקראת זיהוי כלי אחד; השלב הבא הוא צילום `tests/test_images/empty.jpg` באותה פוזיציה, קיבוע 4 פינות (`--corners`) וכיול `ClassifierConfig` לפני מעבר למיקום פיזי (`hand_eye_calibration.yaml` ו-`armpi_robot.py`). |
| 2026-12-30 19:22 | הצלחה / כשל חלקי | צולמה `tests/test_images/empty.jpg` באותה פוזיציה מכוילת (`5=580, 4=790, 3=130`) ונשמרה ב-`main`, אך `detect_board` עדיין נכשל עליה אוטומטית ונדרש כיול פינות/אלגוריתם זיהוי. |
| 2026-12-30 19:23 | כישלון ← הצלחה | `findChessboardCornersSB` הרגיל נכשל על `empty.jpg` (`checker_score=1.173 < 1.5`), ועם `CALIB_CB_EXHAUSTIVE | CALIB_CB_NORMALIZE_IMAGE` זוהו אוטומטית כל 49 הפינות הפנימיות ו-4 פינות הלוח החיצוניות. |
| 2026-12-30 19:54 | כישלון | ניסיון ראשון להרמת המלך הלבן (`e1`) עם `vision_pick_white_king.py` נכשל כי מגבלת `y<=0.24` עצרה את הזרוע רחוק מדי וסגירת תפסן `420` הייתה רחבה מדי. |
| 2026-12-30 19:56 | כישלון | ניסיון שני (`y<=0.28`, תפסן `580`) משך את הזרוע קדימה מדי ל-`y=0.28` והפיל כלים סביב `d1/e1/e2`, כי סף ה-HSV הלבן זיהה גם משבצות לבנות ריקות כמטרה. |
| 2026-12-30 20:01 | כישלון ← התקדמות | בניסיון השלישי ROI ממוקד ב-`e1` ננעל על המלך, אך ירידה לבסיס המשופע (`z=-0.065`) החליקה אותו קדימה. |
| 2026-12-30 20:03 | הצלחה! | ניסיון רביעי ב-`(x=0.015, y=0.255, z=-0.042)` עם תפיסת צוואר המלך (`GRIP=620`) הרים את המלך הלבן באוויר בלי להפיל אף כלי אחר (`scripts/vision_pick_white_king.py`). |
| 2026-12-30 20:16 | הצלחה | נכתב ונבדק תחבירית ולוגית על `empty.jpg` הסקריפט `scripts/auto_calibrate_board.py` ליישור עצמי של השלדה (`SetVelocity`) והזרוע ושמירת פינות הלוח ל-`config/board_calibration.yaml`. |
| 2026-12-30 20:27 | הצלחה / ממתין להרצה | נוסף ל-`main` קובץ הטסט `tests/integration/test_robot_vision_and_calibration.py` ועדכון סיכום ספרינט 2 בתיעוד; הרובוט נותק בסיום היום והרצת `pytest` עליו תתבצע בסשן הבא. |

## תקלות פתוחות / תזכורות
- **סוללה נמוכה:** מתח `6.51V` נמדד ב-`19:03` — לטעון את הסוללה.
- **חיסכון בחשמל ב-Windows:** כיבוי `Energy-Efficient Ethernet`, `Green Ethernet` ו-`Power Saving Mode` ב-Realtek דורש PowerShell כמנהל (נכשל ב-`Access is denied` ללא הרשאות).
- **חומרה/כבל:** תזוזות קלות של הלפטופ עלולות לגרום ל-`Link is Down` פיזי בשקע RJ45.
- **חזרה ל-DHCP בעתיד:** אם הכבל יחובר לראוטר רגיל, להריץ `sudo nmcli con modify "Wired connection 1" ipv4.method auto && sudo nmcli con up "Wired connection 1"`.

## סיכום ספרינט 2 (מטרה: זיהוי כלים על הלוח) — נכון ל-2026-12-30
- **מה הושג:** צילום לוח מלא (`tests/test_images/position.jpg`) ולוח ריק (`tests/test_images/empty.jpg`), אימות זיהוי פינות אוטומטי (`findChessboardCornersSB` עם `CALIB_CB_EXHAUSTIVE | CALIB_CB_NORMALIZE_IMAGE`), הרמת המלך הלבן מ-`e1` בהנחיית מצלמה (`scripts/vision_pick_white_king.py`), כתיבת סקריפט כיול עצמי עם גלגלים (`scripts/auto_calibrate_board.py`) והוספת טסט אינטגרציה (`tests/integration/test_robot_vision_and_calibration.py`).
- **מה נשאר לסיום ספרינט 2:** כיול ספי `ClassifierConfig` (`src/vision/piece_classifier.py`) על `empty.jpg` + `position.jpg` כך ש-`recognize_board` יחזיר במדויק 16 לבנים, 16 שחורים ו-32 ריקות (כרגע מחזיר 28/34 בגלל ספים סינתטיים).

## ממצאים חשובים ומדריך מהיר לסשן הבא
- **רשת ו-SSH:** מוגדר IPv4 סטטי `192.168.137.2/24` על `eth0` (`pi@192.168.137.2` / `pi@raspberrypi.local`, סיסמה `raspberrypi`).
- **מצלמה וקונטיינר:** `usb_cam_node` מחזיק את `/dev/video0`, לכן מצלמים דרך `http://localhost:8080/snapshot?topic=/usb_cam/image_raw&quality=95`. הקונטיינר `armpi_pro` מריץ **Python 3.8** (הימנעו מ-`tuple[...]` בקוד שרץ בתוך ROS).
- **זרוע ו-ArmIK:** ב-`RawIdPosDur`, השדה `duration` הוא ב**שניות (`float64`)** ולא באלפיות שנייה. פוזיציית התצפית המכוילת היא `(1=75, 2=500, 3=130, 4=790, 5=580, 6=500)`.
- **תפיסת כלי (`e1`):** יש לתפוס בצוואר הכלי מתחת לכתר (`z=-0.042m`, סגירה `620`) ולא בבסיס המשופע (`z=-0.065m`).
- **שלדה (Mecanum):** `/chassis_control/set_velocity` (`SetVelocity`): `90°` קדימה, `270°` אחורה, `0°` ימינה, `180°` שמאלה; תמיד לפרסם `(0, 0, 0)` אחרי כל פולס.
- **ראייה ממוחשבת:** זיהוי פינות הלוח הריק עובד אוטומטית עם `findChessboardCornersSB(..., CALIB_CB_EXHAUSTIVE | CALIB_CB_NORMALIZE_IMAGE)`. אין להסתמך על סף HSV לבן בלבד (מזהה גם משבצות ריקות).
- **הרצה מהירה בפעם הבאה (לוח ריק מול הרובוט):**
  1. `python3 scripts/auto_calibrate_board.py --align-chassis` (יישור אוטומטי + `tests/test_images/empty.jpg` + `config/board_calibration.yaml`).
  2. `python3 scripts/vision_pick_white_king.py` (בדיקה והרמה בהנחיית מצלמה).
