# Punto de control — cierre del incremento 2 (grilla completa y referencia)

**Fecha:** 17/11/2026 · **Estado:** aprobado el 17/11/2026, con un cambio: el tope de rondas de XGBoost en la referencia pasa de 500 a 1.000 (ver «Actualización posterior a la aprobación»).

## Qué se corrió

- **Grilla:** 28 condiciones (20 binarias, 8 multiclase) × 5 repeticiones = **140 unidades**, cada una con RF, XGBoost, QSVC (simulado), SVM clásico (control) y las dos líneas de base `DummyClassifier`.
- **Ejecución:** `make grid-detached`, `n_jobs = 7` procesos, 1 hilo por modelo. Del 17/11 16:19 al 17/11 20:58 (**≈ 4 h 39 min** de reloj), **0 fallas, 0 inviables**. La calibración final contra el piloto fue 1,36 (las unidades tardaron un 36 % más que lo estimado con 4 procesos).
- **Verificado:** 560 resultados de modelo + 140 de líneas de base en `runs/`; 112 artefactos en `artifacts/` (solo r = 0: 28 condiciones × 4 modelos), los 112 SHA-256 verifican; ningún archivo de error; los 560 registros dicen `n_jobs = 7`. Ningún resultado tiene `flag_no_convergio` ni `flag_kernel_concentrado` en verdadero.
- **Referencia (2.9):** `make reference` con los hiperparámetros propuestos y aprobados el 17/11 (tope de XGBoost llevado a 1.000 rondas después de la aprobación); RF ≈ 2,6–2,8 min por tarea y XGBoost 1,2 min (binaria) y 5,2 min (multiclase) con 7 hilos.
- **Suite completa después de todo:** experimental 123 ✓, servicio 5 ✓, interfaz 1 ✓.

## Cómo leer las tablas

- **F1 macro de prueba:** sobre el conjunto común de 10.000 flujos; **media ± desvío estándar muestral (ddof = 1) entre las 5 repeticiones** (r = 0..4, semillas 42..46 para la submuestra y los pliegues). Es descriptivo: las pruebas estadísticas son del incremento 3.
- **Dummy (most_frequent)** predice siempre la clase mayoritaria de la submuestra, así que su F1 no varía entre repeticiones (desvío 0). **Dummy (stratified)** usa la semilla 42 + r.
- **Tiempos:** segundos de reloj con 1 hilo por modelo, media ± desvío entre repeticiones. *Búsqueda CV* = toda la búsqueda de hiperparámetros en los 5 pliegues (en el QSVC incluye calcular las matrices de kernel). *Entrenamiento final* = reajuste con los mejores hiperparámetros sobre toda la submuestra (en el QSVC, matriz de kernel + SVC). *Inferencia* = predicción de los 10.000 flujos de prueba dividida por 10.000 (en el QSVC incluye el kernel contra los flujos de entrenamiento). No incluye la importancia por permutación. Las líneas de base no tienen tiempos.
- **Origen de las cifras:** `make grid-summary` → `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv`; la referencia sale de `results/referencia_pool_completo.csv`. Las tablas de abajo se generaron desde esos archivos, sin cifras copiadas a mano.

## Tarea binaria — F1 macro de prueba

| Condición | n | Prop. ataque | Modelo | F1 macro (media ± desvío) |
|---|---:|---:|---|---:|
| `binary_n0250_p05` | 250 | 0,05 | Random Forest | 0,846 ± 0,023 |
| `binary_n0250_p05` | 250 | 0,05 | XGBoost | 0,740 ± 0,137 |
| `binary_n0250_p05` | 250 | 0,05 | QSVC (simulado) | 0,753 ± 0,074 |
| `binary_n0250_p05` | 250 | 0,05 | SVM clásico (control) | 0,738 ± 0,082 |
| `binary_n0250_p05` | 250 | 0,05 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0250_p05` | 250 | 0,05 | Dummy (stratified) | 0,476 ± 0,001 |
| `binary_n0250_p10` | 250 | 0,10 | Random Forest | 0,882 ± 0,027 |
| `binary_n0250_p10` | 250 | 0,10 | XGBoost | 0,863 ± 0,025 |
| `binary_n0250_p10` | 250 | 0,10 | QSVC (simulado) | 0,779 ± 0,066 |
| `binary_n0250_p10` | 250 | 0,10 | SVM clásico (control) | 0,783 ± 0,050 |
| `binary_n0250_p10` | 250 | 0,10 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0250_p10` | 250 | 0,10 | Dummy (stratified) | 0,491 ± 0,006 |
| `binary_n0250_p20` | 250 | 0,20 | Random Forest | 0,900 ± 0,022 |
| `binary_n0250_p20` | 250 | 0,20 | XGBoost | 0,873 ± 0,028 |
| `binary_n0250_p20` | 250 | 0,20 | QSVC (simulado) | 0,846 ± 0,019 |
| `binary_n0250_p20` | 250 | 0,20 | SVM clásico (control) | 0,861 ± 0,020 |
| `binary_n0250_p20` | 250 | 0,20 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0250_p20` | 250 | 0,20 | Dummy (stratified) | 0,497 ± 0,002 |
| `binary_n0250_p50` | 250 | 0,50 | Random Forest | 0,875 ± 0,019 |
| `binary_n0250_p50` | 250 | 0,50 | XGBoost | 0,853 ± 0,016 |
| `binary_n0250_p50` | 250 | 0,50 | QSVC (simulado) | 0,837 ± 0,038 |
| `binary_n0250_p50` | 250 | 0,50 | SVM clásico (control) | 0,848 ± 0,017 |
| `binary_n0250_p50` | 250 | 0,50 | Dummy (most_frequent) | 0,155 ± 0,000 |
| `binary_n0250_p50` | 250 | 0,50 | Dummy (stratified) | 0,443 ± 0,005 |
| `binary_n0500_p05` | 500 | 0,05 | Random Forest | 0,836 ± 0,027 |
| `binary_n0500_p05` | 500 | 0,05 | XGBoost | 0,820 ± 0,060 |
| `binary_n0500_p05` | 500 | 0,05 | QSVC (simulado) | 0,725 ± 0,036 |
| `binary_n0500_p05` | 500 | 0,05 | SVM clásico (control) | 0,717 ± 0,047 |
| `binary_n0500_p05` | 500 | 0,05 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0500_p05` | 500 | 0,05 | Dummy (stratified) | 0,476 ± 0,001 |
| `binary_n0500_p10` | 500 | 0,10 | Random Forest | 0,923 ± 0,013 |
| `binary_n0500_p10` | 500 | 0,10 | XGBoost | 0,916 ± 0,012 |
| `binary_n0500_p10` | 500 | 0,10 | QSVC (simulado) | 0,835 ± 0,017 |
| `binary_n0500_p10` | 500 | 0,10 | SVM clásico (control) | 0,856 ± 0,015 |
| `binary_n0500_p10` | 500 | 0,10 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0500_p10` | 500 | 0,10 | Dummy (stratified) | 0,491 ± 0,006 |
| `binary_n0500_p20` | 500 | 0,20 | Random Forest | 0,940 ± 0,004 |
| `binary_n0500_p20` | 500 | 0,20 | XGBoost | 0,933 ± 0,010 |
| `binary_n0500_p20` | 500 | 0,20 | QSVC (simulado) | 0,877 ± 0,019 |
| `binary_n0500_p20` | 500 | 0,20 | SVM clásico (control) | 0,884 ± 0,013 |
| `binary_n0500_p20` | 500 | 0,20 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n0500_p20` | 500 | 0,20 | Dummy (stratified) | 0,497 ± 0,002 |
| `binary_n0500_p50` | 500 | 0,50 | Random Forest | 0,909 ± 0,022 |
| `binary_n0500_p50` | 500 | 0,50 | XGBoost | 0,893 ± 0,014 |
| `binary_n0500_p50` | 500 | 0,50 | QSVC (simulado) | 0,872 ± 0,015 |
| `binary_n0500_p50` | 500 | 0,50 | SVM clásico (control) | 0,875 ± 0,021 |
| `binary_n0500_p50` | 500 | 0,50 | Dummy (most_frequent) | 0,155 ± 0,000 |
| `binary_n0500_p50` | 500 | 0,50 | Dummy (stratified) | 0,443 ± 0,005 |
| `binary_n1000_p05` | 1000 | 0,05 | Random Forest | 0,902 ± 0,023 |
| `binary_n1000_p05` | 1000 | 0,05 | XGBoost | 0,901 ± 0,023 |
| `binary_n1000_p05` | 1000 | 0,05 | QSVC (simulado) | 0,814 ± 0,015 |
| `binary_n1000_p05` | 1000 | 0,05 | SVM clásico (control) | 0,822 ± 0,036 |
| `binary_n1000_p05` | 1000 | 0,05 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n1000_p05` | 1000 | 0,05 | Dummy (stratified) | 0,476 ± 0,001 |
| `binary_n1000_p10` | 1000 | 0,10 | Random Forest | 0,938 ± 0,009 |
| `binary_n1000_p10` | 1000 | 0,10 | XGBoost | 0,934 ± 0,013 |
| `binary_n1000_p10` | 1000 | 0,10 | QSVC (simulado) | 0,875 ± 0,014 |
| `binary_n1000_p10` | 1000 | 0,10 | SVM clásico (control) | 0,880 ± 0,007 |
| `binary_n1000_p10` | 1000 | 0,10 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n1000_p10` | 1000 | 0,10 | Dummy (stratified) | 0,491 ± 0,006 |
| `binary_n1000_p20` | 1000 | 0,20 | Random Forest | 0,948 ± 0,002 |
| `binary_n1000_p20` | 1000 | 0,20 | XGBoost | 0,946 ± 0,010 |
| `binary_n1000_p20` | 1000 | 0,20 | QSVC (simulado) | 0,901 ± 0,010 |
| `binary_n1000_p20` | 1000 | 0,20 | SVM clásico (control) | 0,897 ± 0,013 |
| `binary_n1000_p20` | 1000 | 0,20 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n1000_p20` | 1000 | 0,20 | Dummy (stratified) | 0,497 ± 0,002 |
| `binary_n1000_p50` | 1000 | 0,50 | Random Forest | 0,935 ± 0,009 |
| `binary_n1000_p50` | 1000 | 0,50 | XGBoost | 0,919 ± 0,008 |
| `binary_n1000_p50` | 1000 | 0,50 | QSVC (simulado) | 0,894 ± 0,018 |
| `binary_n1000_p50` | 1000 | 0,50 | SVM clásico (control) | 0,881 ± 0,010 |
| `binary_n1000_p50` | 1000 | 0,50 | Dummy (most_frequent) | 0,155 ± 0,000 |
| `binary_n1000_p50` | 1000 | 0,50 | Dummy (stratified) | 0,443 ± 0,005 |
| `binary_n2000_p05` | 2000 | 0,05 | Random Forest | 0,933 ± 0,011 |
| `binary_n2000_p05` | 2000 | 0,05 | XGBoost | 0,938 ± 0,004 |
| `binary_n2000_p05` | 2000 | 0,05 | QSVC (simulado) | 0,852 ± 0,015 |
| `binary_n2000_p05` | 2000 | 0,05 | SVM clásico (control) | 0,850 ± 0,016 |
| `binary_n2000_p05` | 2000 | 0,05 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n2000_p05` | 2000 | 0,05 | Dummy (stratified) | 0,476 ± 0,001 |
| `binary_n2000_p10` | 2000 | 0,10 | Random Forest | 0,952 ± 0,004 |
| `binary_n2000_p10` | 2000 | 0,10 | XGBoost | 0,951 ± 0,007 |
| `binary_n2000_p10` | 2000 | 0,10 | QSVC (simulado) | 0,891 ± 0,019 |
| `binary_n2000_p10` | 2000 | 0,10 | SVM clásico (control) | 0,896 ± 0,009 |
| `binary_n2000_p10` | 2000 | 0,10 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n2000_p10` | 2000 | 0,10 | Dummy (stratified) | 0,491 ± 0,006 |
| `binary_n2000_p20` | 2000 | 0,20 | Random Forest | 0,957 ± 0,005 |
| `binary_n2000_p20` | 2000 | 0,20 | XGBoost | 0,952 ± 0,004 |
| `binary_n2000_p20` | 2000 | 0,20 | QSVC (simulado) | 0,909 ± 0,008 |
| `binary_n2000_p20` | 2000 | 0,20 | SVM clásico (control) | 0,904 ± 0,012 |
| `binary_n2000_p20` | 2000 | 0,20 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n2000_p20` | 2000 | 0,20 | Dummy (stratified) | 0,497 ± 0,002 |
| `binary_n2000_p50` | 2000 | 0,50 | Random Forest | 0,942 ± 0,002 |
| `binary_n2000_p50` | 2000 | 0,50 | XGBoost | 0,930 ± 0,003 |
| `binary_n2000_p50` | 2000 | 0,50 | QSVC (simulado) | 0,913 ± 0,009 |
| `binary_n2000_p50` | 2000 | 0,50 | SVM clásico (control) | 0,910 ± 0,012 |
| `binary_n2000_p50` | 2000 | 0,50 | Dummy (most_frequent) | 0,155 ± 0,000 |
| `binary_n2000_p50` | 2000 | 0,50 | Dummy (stratified) | 0,443 ± 0,005 |
| `binary_n4000_p05` | 4000 | 0,05 | Random Forest | 0,947 ± 0,007 |
| `binary_n4000_p05` | 4000 | 0,05 | XGBoost | 0,952 ± 0,005 |
| `binary_n4000_p05` | 4000 | 0,05 | QSVC (simulado) | 0,863 ± 0,013 |
| `binary_n4000_p05` | 4000 | 0,05 | SVM clásico (control) | 0,863 ± 0,005 |
| `binary_n4000_p05` | 4000 | 0,05 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n4000_p05` | 4000 | 0,05 | Dummy (stratified) | 0,476 ± 0,001 |
| `binary_n4000_p10` | 4000 | 0,10 | Random Forest | 0,958 ± 0,006 |
| `binary_n4000_p10` | 4000 | 0,10 | XGBoost | 0,960 ± 0,004 |
| `binary_n4000_p10` | 4000 | 0,10 | QSVC (simulado) | 0,900 ± 0,009 |
| `binary_n4000_p10` | 4000 | 0,10 | SVM clásico (control) | 0,893 ± 0,017 |
| `binary_n4000_p10` | 4000 | 0,10 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n4000_p10` | 4000 | 0,10 | Dummy (stratified) | 0,491 ± 0,006 |
| `binary_n4000_p20` | 4000 | 0,20 | Random Forest | 0,970 ± 0,002 |
| `binary_n4000_p20` | 4000 | 0,20 | XGBoost | 0,969 ± 0,004 |
| `binary_n4000_p20` | 4000 | 0,20 | QSVC (simulado) | 0,915 ± 0,013 |
| `binary_n4000_p20` | 4000 | 0,20 | SVM clásico (control) | 0,907 ± 0,008 |
| `binary_n4000_p20` | 4000 | 0,20 | Dummy (most_frequent) | 0,449 ± 0,000 |
| `binary_n4000_p20` | 4000 | 0,20 | Dummy (stratified) | 0,497 ± 0,002 |
| `binary_n4000_p50` | 4000 | 0,50 | Random Forest | 0,961 ± 0,006 |
| `binary_n4000_p50` | 4000 | 0,50 | XGBoost | 0,953 ± 0,006 |
| `binary_n4000_p50` | 4000 | 0,50 | QSVC (simulado) | 0,908 ± 0,012 |
| `binary_n4000_p50` | 4000 | 0,50 | SVM clásico (control) | 0,901 ± 0,008 |
| `binary_n4000_p50` | 4000 | 0,50 | Dummy (most_frequent) | 0,155 ± 0,000 |
| `binary_n4000_p50` | 4000 | 0,50 | Dummy (stratified) | 0,443 ± 0,005 |

## Tarea multiclase — F1 macro de prueba

| Condición | n | Prop. ataque | Modelo | F1 macro (media ± desvío) |
|---|---:|---:|---|---:|
| `multiclass_n0250_p50` | 250 | 0,50 | Random Forest | 0,777 ± 0,030 |
| `multiclass_n0250_p50` | 250 | 0,50 | XGBoost | 0,745 ± 0,031 |
| `multiclass_n0250_p50` | 250 | 0,50 | QSVC (simulado) | 0,711 ± 0,041 |
| `multiclass_n0250_p50` | 250 | 0,50 | SVM clásico (control) | 0,724 ± 0,033 |
| `multiclass_n0250_p50` | 250 | 0,50 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n0250_p50` | 250 | 0,50 | Dummy (stratified) | 0,120 ± 0,002 |
| `multiclass_n0500_p50` | 500 | 0,50 | Random Forest | 0,824 ± 0,034 |
| `multiclass_n0500_p50` | 500 | 0,50 | XGBoost | 0,787 ± 0,009 |
| `multiclass_n0500_p50` | 500 | 0,50 | QSVC (simulado) | 0,738 ± 0,020 |
| `multiclass_n0500_p50` | 500 | 0,50 | SVM clásico (control) | 0,759 ± 0,021 |
| `multiclass_n0500_p50` | 500 | 0,50 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n0500_p50` | 500 | 0,50 | Dummy (stratified) | 0,120 ± 0,003 |
| `multiclass_n1000_p50` | 1000 | 0,50 | Random Forest | 0,854 ± 0,023 |
| `multiclass_n1000_p50` | 1000 | 0,50 | XGBoost | 0,833 ± 0,020 |
| `multiclass_n1000_p50` | 1000 | 0,50 | QSVC (simulado) | 0,788 ± 0,016 |
| `multiclass_n1000_p50` | 1000 | 0,50 | SVM clásico (control) | 0,789 ± 0,016 |
| `multiclass_n1000_p50` | 1000 | 0,50 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n1000_p50` | 1000 | 0,50 | Dummy (stratified) | 0,120 ± 0,003 |
| `multiclass_n2000_p05` | 2000 | 0,05 | Random Forest | 0,837 ± 0,011 |
| `multiclass_n2000_p05` | 2000 | 0,05 | XGBoost | 0,821 ± 0,017 |
| `multiclass_n2000_p05` | 2000 | 0,05 | QSVC (simulado) | 0,598 ± 0,101 |
| `multiclass_n2000_p05` | 2000 | 0,05 | SVM clásico (control) | 0,578 ± 0,048 |
| `multiclass_n2000_p05` | 2000 | 0,05 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n2000_p05` | 2000 | 0,05 | Dummy (stratified) | 0,137 ± 0,001 |
| `multiclass_n2000_p10` | 2000 | 0,10 | Random Forest | 0,887 ± 0,013 |
| `multiclass_n2000_p10` | 2000 | 0,10 | XGBoost | 0,882 ± 0,011 |
| `multiclass_n2000_p10` | 2000 | 0,10 | QSVC (simulado) | 0,743 ± 0,092 |
| `multiclass_n2000_p10` | 2000 | 0,10 | SVM clásico (control) | 0,720 ± 0,086 |
| `multiclass_n2000_p10` | 2000 | 0,10 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n2000_p10` | 2000 | 0,10 | Dummy (stratified) | 0,136 ± 0,006 |
| `multiclass_n2000_p20` | 2000 | 0,20 | Random Forest | 0,915 ± 0,009 |
| `multiclass_n2000_p20` | 2000 | 0,20 | XGBoost | 0,899 ± 0,009 |
| `multiclass_n2000_p20` | 2000 | 0,20 | QSVC (simulado) | 0,827 ± 0,005 |
| `multiclass_n2000_p20` | 2000 | 0,20 | SVM clásico (control) | 0,830 ± 0,008 |
| `multiclass_n2000_p20` | 2000 | 0,20 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n2000_p20` | 2000 | 0,20 | Dummy (stratified) | 0,138 ± 0,002 |
| `multiclass_n2000_p50` | 2000 | 0,50 | Random Forest | 0,879 ± 0,009 |
| `multiclass_n2000_p50` | 2000 | 0,50 | XGBoost | 0,866 ± 0,017 |
| `multiclass_n2000_p50` | 2000 | 0,50 | QSVC (simulado) | 0,811 ± 0,014 |
| `multiclass_n2000_p50` | 2000 | 0,50 | SVM clásico (control) | 0,806 ± 0,017 |
| `multiclass_n2000_p50` | 2000 | 0,50 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n2000_p50` | 2000 | 0,50 | Dummy (stratified) | 0,119 ± 0,003 |
| `multiclass_n4000_p50` | 4000 | 0,50 | Random Forest | 0,898 ± 0,017 |
| `multiclass_n4000_p50` | 4000 | 0,50 | XGBoost | 0,889 ± 0,012 |
| `multiclass_n4000_p50` | 4000 | 0,50 | QSVC (simulado) | 0,823 ± 0,018 |
| `multiclass_n4000_p50` | 4000 | 0,50 | SVM clásico (control) | 0,818 ± 0,013 |
| `multiclass_n4000_p50` | 4000 | 0,50 | Dummy (most_frequent) | 0,128 ± 0,000 |
| `multiclass_n4000_p50` | 4000 | 0,50 | Dummy (stratified) | 0,119 ± 0,001 |

## Referencia: pool completo, todos los atributos (fuera de la comparación)

Random Forest y XGBoost entrenados con todo el pool (2.222.257 flujos con etiqueta de tarea: el pool de 2.222.304 menos Infiltración y Heartbleed), los 68 atributos, **sin PCA, sin submuestra, sin búsqueda de hiperparámetros**, con 7 hilos. **No es comparable** con la grilla (otro volumen, otros atributos, multihilo): sirve como techo de lo que alcanzan los modelos clásicos con todos los datos.

Hiperparámetros: RF 100 árboles, `max_depth=None`, `min_samples_leaf=1`. XGBoost `max_depth=6`, `learning_rate=0.1`, hasta **1.000** rondas, early stopping de 20 rondas sobre un 10 % estratificado del pool (nunca la prueba); XGBoost entrena con el 90 % restante.

| Tarea | Modelo | n entrenamiento | Atributos | F1 macro prueba | Accuracy prueba | Entrenamiento (s) | n_jobs |
|---|---|---:|---:|---:|---:|---:|---:|
| Binaria | Random Forest | 2.222.257 | 68 | 0,9928 | 0,9957 | 157 | 7 |
| Binaria | XGBoost | 2.222.257 | 68 | 0,9931 | 0,9959 | 73 | 7 |
| Multiclase | Random Forest | 2.222.257 | 68 | 0,9626 | 0,9953 | 169 | 7 |
| Multiclase | XGBoost | 2.222.257 | 68 | 0,9621 | 0,9955 | 311 | 7 |

| Tarea | Modelo | Ronda óptima (`best_iteration`) |
|---|---|---:|
| Binaria | XGBoost | 675 de 1.000 (el early stopping cortó) |
| Multiclase | XGBoost | 390 de 1.000 (el early stopping cortó; igual que con tope 500) |

Recall de ataque por familia en la binaria (prueba; Benigno = especificidad):

| Modelo | Benigno | DoS | DDoS | PortScan | FuerzaBruta | Web | Botnet |
|---|---:|---:|---:|---:|---:|---:|---:|
| Random Forest | 0,9994 | 0,9988 | 1,0000 | 0,9900 | 1,0000 | 0,9600 | 0,6800 |
| XGBoost | 0,9999 | 0,9988 | 1,0000 | 1,0000 | 1,0000 | 0,9600 | 0,6500 |

## Tiempos por modelo

### Total de cómputo de la grilla (suma de las unidades, horas-núcleo)

| Tarea | Modelo | Unidades | Búsqueda CV (h) | Entrenamiento final (h) | Inferencia de prueba (h) | Importancia (h) | Total (h) |
|---|---|---:|---:|---:|---:|---:|---:|
| Binaria | Random Forest | 100 | 0,41 | 0,01 | 0,00 | 0,25 | 0,67 |
| Binaria | XGBoost | 100 | 0,06 | 0,00 | 0,00 | 0,10 | 0,17 |
| Binaria | QSVC (simulado) | 100 | 17,29 | 0,90 | 3,80 | — | 21,99 |
| Binaria | SVM clásico (control) | 100 | 0,04 | 0,00 | 0,01 | — | 0,04 |
| Multiclase | Random Forest | 40 | 0,19 | 0,00 | 0,00 | 0,12 | 0,32 |
| Multiclase | XGBoost | 40 | 0,11 | 0,01 | 0,00 | 0,12 | 0,24 |
| Multiclase | QSVC (simulado) | 40 | 7,02 | 0,36 | 1,64 | — | 9,01 |
| Multiclase | SVM clásico (control) | 40 | 0,03 | 0,00 | 0,00 | — | 0,03 |

Suma ≈ 32,5 horas-núcleo, coherente con 4 h 39 min × 7 procesos. El QSVC (simulado) se lleva ≈ 95 % del cómputo.

### Tarea binaria — por condición

| Condición | Modelo | Búsqueda CV (s) | Entrenamiento final (s) | Inferencia (ms/flujo) |
|---|---|---:|---:|---:|
| `binary_n0250_p05` | Random Forest | 9,1 ± 0,694 | 0,113 ± 0,033 | 0,0029 ± 0,0006 |
| `binary_n0250_p05` | XGBoost | 0,464 ± 0,077 | 0,019 ± 0,009 | 0,0012 ± 0,0004 |
| `binary_n0250_p05` | QSVC (simulado) | 31,4 ± 1,5 | 1,0 ± 0,126 | 4,4715 ± 0,1640 |
| `binary_n0250_p05` | SVM clásico (control) | 0,064 ± 0,015 | 0,001 ± 0,000 | 0,0035 ± 0,0012 |
| `binary_n0250_p10` | Random Forest | 9,4 ± 1,0 | 0,183 ± 0,088 | 0,0045 ± 0,0017 |
| `binary_n0250_p10` | XGBoost | 0,598 ± 0,103 | 0,021 ± 0,008 | 0,0012 ± 0,0003 |
| `binary_n0250_p10` | QSVC (simulado) | 34,2 ± 1,1 | 1,1 ± 0,361 | 4,5897 ± 0,2288 |
| `binary_n0250_p10` | SVM clásico (control) | 0,068 ± 0,014 | 0,002 ± 0,000 | 0,0052 ± 0,0007 |
| `binary_n0250_p20` | Random Forest | 9,7 ± 0,934 | 0,125 ± 0,044 | 0,0042 ± 0,0012 |
| `binary_n0250_p20` | XGBoost | 1,0 ± 0,133 | 0,042 ± 0,008 | 0,0019 ± 0,0003 |
| `binary_n0250_p20` | QSVC (simulado) | 35,0 ± 0,966 | 1,3 ± 0,155 | 4,7382 ± 0,2061 |
| `binary_n0250_p20` | SVM clásico (control) | 0,084 ± 0,022 | 0,002 ± 0,001 | 0,0064 ± 0,0022 |
| `binary_n0250_p50` | Random Forest | 9,8 ± 0,729 | 0,210 ± 0,078 | 0,0059 ± 0,0018 |
| `binary_n0250_p50` | XGBoost | 1,1 ± 0,164 | 0,048 ± 0,014 | 0,0019 ± 0,0004 |
| `binary_n0250_p50` | QSVC (simulado) | 33,6 ± 1,8 | 1,1 ± 0,364 | 4,5284 ± 0,1727 |
| `binary_n0250_p50` | SVM clásico (control) | 0,080 ± 0,018 | 0,002 ± 0,001 | 0,0076 ± 0,0016 |
| `binary_n0500_p05` | Random Forest | 9,6 ± 0,837 | 0,137 ± 0,057 | 0,0036 ± 0,0011 |
| `binary_n0500_p05` | XGBoost | 0,933 ± 0,273 | 0,026 ± 0,007 | 0,0014 ± 0,0004 |
| `binary_n0500_p05` | QSVC (simulado) | 77,6 ± 3,2 | 3,2 ± 0,740 | 6,2743 ± 0,1802 |
| `binary_n0500_p05` | SVM clásico (control) | 0,112 ± 0,023 | 0,003 ± 0,001 | 0,0063 ± 0,0026 |
| `binary_n0500_p10` | Random Forest | 10,2 ± 0,722 | 0,230 ± 0,095 | 0,0056 ± 0,0020 |
| `binary_n0500_p10` | XGBoost | 1,0 ± 0,253 | 0,036 ± 0,013 | 0,0016 ± 0,0003 |
| `binary_n0500_p10` | QSVC (simulado) | 78,9 ± 6,3 | 3,4 ± 0,827 | 6,4943 ± 0,2031 |
| `binary_n0500_p10` | SVM clásico (control) | 0,125 ± 0,036 | 0,004 ± 0,001 | 0,0087 ± 0,0034 |
| `binary_n0500_p20` | Random Forest | 10,1 ± 0,802 | 0,231 ± 0,059 | 0,0058 ± 0,0014 |
| `binary_n0500_p20` | XGBoost | 1,3 ± 0,188 | 0,055 ± 0,030 | 0,0020 ± 0,0009 |
| `binary_n0500_p20` | QSVC (simulado) | 81,1 ± 4,8 | 3,2 ± 0,801 | 6,4748 ± 0,2495 |
| `binary_n0500_p20` | SVM clásico (control) | 0,144 ± 0,016 | 0,004 ± 0,000 | 0,0099 ± 0,0019 |
| `binary_n0500_p50` | Random Forest | 10,7 ± 0,823 | 0,201 ± 0,125 | 0,0059 ± 0,0027 |
| `binary_n0500_p50` | XGBoost | 1,5 ± 0,362 | 0,068 ± 0,025 | 0,0024 ± 0,0010 |
| `binary_n0500_p50` | QSVC (simulado) | 77,3 ± 3,0 | 3,1 ± 0,399 | 6,3138 ± 0,2654 |
| `binary_n0500_p50` | SVM clásico (control) | 0,175 ± 0,048 | 0,004 ± 0,001 | 0,0116 ± 0,0045 |
| `binary_n1000_p05` | Random Forest | 12,2 ± 0,795 | 0,244 ± 0,117 | 0,0050 ± 0,0019 |
| `binary_n1000_p05` | XGBoost | 1,7 ± 0,477 | 0,063 ± 0,031 | 0,0024 ± 0,0011 |
| `binary_n1000_p05` | QSVC (simulado) | 217 ± 8,4 | 9,5 ± 1,6 | 10,1874 ± 0,8864 |
| `binary_n1000_p05` | SVM clásico (control) | 0,293 ± 0,064 | 0,009 ± 0,002 | 0,0117 ± 0,0020 |
| `binary_n1000_p10` | Random Forest | 12,8 ± 0,731 | 0,257 ± 0,084 | 0,0054 ± 0,0014 |
| `binary_n1000_p10` | XGBoost | 2,0 ± 0,233 | 0,070 ± 0,021 | 0,0022 ± 0,0008 |
| `binary_n1000_p10` | QSVC (simulado) | 232 ± 12,8 | 10,5 ± 0,833 | 10,8389 ± 0,3899 |
| `binary_n1000_p10` | SVM clásico (control) | 0,416 ± 0,077 | 0,012 ± 0,003 | 0,0156 ± 0,0034 |
| `binary_n1000_p20` | Random Forest | 13,6 ± 1,1 | 0,227 ± 0,098 | 0,0052 ± 0,0024 |
| `binary_n1000_p20` | XGBoost | 1,8 ± 0,119 | 0,110 ± 0,045 | 0,0033 ± 0,0011 |
| `binary_n1000_p20` | QSVC (simulado) | 238 ± 3,5 | 10,9 ± 0,349 | 10,7331 ± 0,2716 |
| `binary_n1000_p20` | SVM clásico (control) | 0,528 ± 0,112 | 0,012 ± 0,001 | 0,0185 ± 0,0038 |
| `binary_n1000_p50` | Random Forest | 14,4 ± 0,707 | 0,286 ± 0,160 | 0,0072 ± 0,0031 |
| `binary_n1000_p50` | XGBoost | 2,6 ± 0,480 | 0,093 ± 0,042 | 0,0025 ± 0,0008 |
| `binary_n1000_p50` | QSVC (simulado) | 227 ± 7,8 | 9,7 ± 1,1 | 9,8069 ± 0,3832 |
| `binary_n1000_p50` | SVM clásico (control) | 0,525 ± 0,113 | 0,011 ± 0,001 | 0,0158 ± 0,0007 |
| `binary_n2000_p05` | Random Forest | 15,2 ± 2,0 | 0,334 ± 0,170 | 0,0053 ± 0,0025 |
| `binary_n2000_p05` | XGBoost | 2,4 ± 0,415 | 0,084 ± 0,018 | 0,0025 ± 0,0004 |
| `binary_n2000_p05` | QSVC (simulado) | 643 ± 8,4 | 30,0 ± 2,6 | 15,5510 ± 0,3147 |
| `binary_n2000_p05` | SVM clásico (control) | 0,796 ± 0,164 | 0,027 ± 0,006 | 0,0167 ± 0,0009 |
| `binary_n2000_p10` | Random Forest | 16,0 ± 2,3 | 0,320 ± 0,107 | 0,0056 ± 0,0021 |
| `binary_n2000_p10` | XGBoost | 2,9 ± 0,427 | 0,113 ± 0,054 | 0,0031 ± 0,0012 |
| `binary_n2000_p10` | QSVC (simulado) | 640 ± 13,3 | 31,9 ± 5,3 | 16,4668 ± 0,5020 |
| `binary_n2000_p10` | SVM clásico (control) | 1,1 ± 0,171 | 0,030 ± 0,006 | 0,0250 ± 0,0065 |
| `binary_n2000_p20` | Random Forest | 16,7 ± 1,1 | 0,412 ± 0,165 | 0,0069 ± 0,0028 |
| `binary_n2000_p20` | XGBoost | 2,7 ± 0,218 | 0,119 ± 0,074 | 0,0032 ± 0,0019 |
| `binary_n2000_p20` | QSVC (simulado) | 658 ± 6,1 | 33,0 ± 1,6 | 17,3732 ± 0,2593 |
| `binary_n2000_p20` | SVM clásico (control) | 1,7 ± 0,269 | 0,046 ± 0,008 | 0,0316 ± 0,0057 |
| `binary_n2000_p50` | Random Forest | 18,0 ± 2,0 | 0,383 ± 0,083 | 0,0062 ± 0,0019 |
| `binary_n2000_p50` | XGBoost | 3,9 ± 0,721 | 0,168 ± 0,096 | 0,0038 ± 0,0016 |
| `binary_n2000_p50` | QSVC (simulado) | 651 ± 20,4 | 31,5 ± 2,5 | 16,7398 ± 0,8540 |
| `binary_n2000_p50` | SVM clásico (control) | 1,7 ± 0,286 | 0,040 ± 0,008 | 0,0309 ± 0,0023 |
| `binary_n4000_p05` | Random Forest | 22,1 ± 0,649 | 0,754 ± 0,225 | 0,0068 ± 0,0015 |
| `binary_n4000_p05` | XGBoost | 3,1 ± 0,292 | 0,129 ± 0,027 | 0,0031 ± 0,0007 |
| `binary_n4000_p05` | QSVC (simulado) | 2.148 ± 31,5 | 117 ± 5,1 | 30,5925 ± 1,1201 |
| `binary_n4000_p05` | SVM clásico (control) | 2,8 ± 0,607 | 0,096 ± 0,019 | 0,0351 ± 0,0085 |
| `binary_n4000_p10` | Random Forest | 24,0 ± 1,5 | 0,589 ± 0,248 | 0,0059 ± 0,0020 |
| `binary_n4000_p10` | XGBoost | 4,1 ± 0,484 | 0,107 ± 0,018 | 0,0022 ± 0,0002 |
| `binary_n4000_p10` | QSVC (simulado) | 2.115 ± 27,8 | 114 ± 6,1 | 29,8141 ± 0,4134 |
| `binary_n4000_p10` | SVM clásico (control) | 3,6 ± 0,251 | 0,092 ± 0,020 | 0,0390 ± 0,0084 |
| `binary_n4000_p20` | Random Forest | 25,7 ± 0,996 | 0,680 ± 0,277 | 0,0071 ± 0,0024 |
| `binary_n4000_p20` | XGBoost | 5,4 ± 0,828 | 0,172 ± 0,108 | 0,0034 ± 0,0023 |
| `binary_n4000_p20` | QSVC (simulado) | 2.126 ± 24,4 | 119 ± 3,9 | 30,8146 ± 0,6451 |
| `binary_n4000_p20` | SVM clásico (control) | 5,5 ± 1,2 | 0,108 ± 0,032 | 0,0446 ± 0,0086 |
| `binary_n4000_p50` | Random Forest | 25,9 ± 1,8 | 0,932 ± 0,177 | 0,0097 ± 0,0013 |
| `binary_n4000_p50` | XGBoost | 5,3 ± 1,5 | 0,185 ± 0,057 | 0,0034 ± 0,0011 |
| `binary_n4000_p50` | QSVC (simulado) | 2.104 ± 29,2 | 115 ± 5,2 | 30,7850 ± 0,9049 |
| `binary_n4000_p50` | SVM clásico (control) | 7,2 ± 1,2 | 0,121 ± 0,033 | 0,0506 ± 0,0112 |

### Tarea multiclase — por condición

| Condición | Modelo | Búsqueda CV (s) | Entrenamiento final (s) | Inferencia (ms/flujo) |
|---|---|---:|---:|---:|
| `multiclass_n0250_p50` | Random Forest | 9,6 ± 0,964 | 0,161 ± 0,053 | 0,0056 ± 0,0017 |
| `multiclass_n0250_p50` | XGBoost | 3,5 ± 0,741 | 0,264 ± 0,120 | 0,0105 ± 0,0050 |
| `multiclass_n0250_p50` | QSVC (simulado) | 29,1 ± 5,6 | 0,930 ± 0,211 | 3,3621 ± 0,6443 |
| `multiclass_n0250_p50` | SVM clásico (control) | 0,086 ± 0,013 | 0,002 ± 0,000 | 0,0082 ± 0,0015 |
| `multiclass_n0500_p50` | Random Forest | 10,9 ± 0,413 | 0,184 ± 0,072 | 0,0061 ± 0,0020 |
| `multiclass_n0500_p50` | XGBoost | 6,0 ± 0,852 | 0,269 ± 0,097 | 0,0091 ± 0,0042 |
| `multiclass_n0500_p50` | QSVC (simulado) | 80,2 ± 3,0 | 3,3 ± 0,843 | 6,2182 ± 0,2794 |
| `multiclass_n0500_p50` | SVM clásico (control) | 0,303 ± 0,066 | 0,007 ± 0,001 | 0,0161 ± 0,0013 |
| `multiclass_n1000_p50` | Random Forest | 13,6 ± 0,556 | 0,338 ± 0,078 | 0,0084 ± 0,0013 |
| `multiclass_n1000_p50` | XGBoost | 9,2 ± 0,650 | 0,564 ± 0,208 | 0,0178 ± 0,0066 |
| `multiclass_n1000_p50` | QSVC (simulado) | 212 ± 5,8 | 9,5 ± 1,2 | 9,6790 ± 0,4714 |
| `multiclass_n1000_p50` | SVM clásico (control) | 0,795 ± 0,170 | 0,021 ± 0,004 | 0,0306 ± 0,0071 |
| `multiclass_n2000_p05` | Random Forest | 17,7 ± 1,1 | 0,494 ± 0,170 | 0,0073 ± 0,0019 |
| `multiclass_n2000_p05` | XGBoost | 6,9 ± 1,6 | 0,297 ± 0,084 | 0,0100 ± 0,0044 |
| `multiclass_n2000_p05` | QSVC (simulado) | 645 ± 11,9 | 31,8 ± 2,2 | 17,1913 ± 0,6376 |
| `multiclass_n2000_p05` | SVM clásico (control) | 1,3 ± 0,266 | 0,039 ± 0,012 | 0,0256 ± 0,0043 |
| `multiclass_n2000_p10` | Random Forest | 19,4 ± 1,4 | 0,542 ± 0,161 | 0,0081 ± 0,0020 |
| `multiclass_n2000_p10` | XGBoost | 8,6 ± 1,2 | 0,333 ± 0,108 | 0,0102 ± 0,0019 |
| `multiclass_n2000_p10` | QSVC (simulado) | 661 ± 10,1 | 33,3 ± 2,1 | 17,4808 ± 0,3761 |
| `multiclass_n2000_p10` | SVM clásico (control) | 1,7 ± 0,252 | 0,043 ± 0,004 | 0,0347 ± 0,0062 |
| `multiclass_n2000_p20` | Random Forest | 19,7 ± 0,300 | 0,452 ± 0,148 | 0,0076 ± 0,0019 |
| `multiclass_n2000_p20` | XGBoost | 10,7 ± 0,985 | 0,573 ± 0,161 | 0,0146 ± 0,0038 |
| `multiclass_n2000_p20` | QSVC (simulado) | 672 ± 10,7 | 32,2 ± 1,6 | 17,2284 ± 0,5710 |
| `multiclass_n2000_p20` | SVM clásico (control) | 1,9 ± 0,336 | 0,054 ± 0,010 | 0,0386 ± 0,0094 |
| `multiclass_n2000_p50` | Random Forest | 19,9 ± 1,3 | 0,347 ± 0,133 | 0,0069 ± 0,0015 |
| `multiclass_n2000_p50` | XGBoost | 12,9 ± 1,3 | 0,580 ± 0,255 | 0,0141 ± 0,0093 |
| `multiclass_n2000_p50` | QSVC (simulado) | 657 ± 19,1 | 35,1 ± 1,9 | 17,8274 ± 0,6739 |
| `multiclass_n2000_p50` | SVM clásico (control) | 2,8 ± 0,300 | 0,063 ± 0,014 | 0,0498 ± 0,0129 |
| `multiclass_n4000_p50` | Random Forest | 28,5 ± 1,6 | 0,538 ± 0,202 | 0,0066 ± 0,0021 |
| `multiclass_n4000_p50` | XGBoost | 18,6 ± 1,0 | 0,964 ± 0,442 | 0,0191 ± 0,0110 |
| `multiclass_n4000_p50` | QSVC (simulado) | 2.097 ± 12,0 | 110 ± 7,3 | 28,9241 ± 0,8050 |
| `multiclass_n4000_p50` | SVM clásico (control) | 9,0 ± 1,0 | 0,135 ± 0,011 | 0,0703 ± 0,0090 |

## Observaciones (descriptivas, sin pruebas estadísticas)

- **En todas las condiciones, la media de cada modelo supera a la de las dos líneas de base** (diferencia mínima: 0,24 de F1 macro). Las pruebas formales son del incremento 3.
- **XGBoost de referencia en la binaria (resuelto):** con tope 500 había llegado al tope (`best_iteration = 485`). Con tope 1.000, el early stopping corta en la ronda 675. Ver «Actualización posterior a la aprobación».
- **Botnet es la familia más difícil incluso con todo el pool** (recall 0,68 RF y 0,65 XGBoost en la referencia binaria).
- La importancia por permutación (RF y XGBoost) suma ≈ 0,6 h-núcleo y no está en las tablas por condición.

## Cambios desde el punto de control 2.8

- Grilla completa con `n_jobs = 7` (P10); los resultados de `grid-smoke` (medidos con 4 procesos) quedaron archivados en `runs_archive/2.8-grid-smoke/` y la grilla reprodujo esas unidades.
- Dummy estratificado con semilla 42 + r; hash de configuración independiente de la definición de la grilla y de la sección `reference`.
- Referencia (2.9) corrida; cuaderno de contingencia de Colab (2.10) escrito (no hizo falta usarlo).
- Nuevo comando `make grid-summary` (resumen descriptivo de la grilla, con prueba sobre datos sintéticos).

## Actualización posterior a la aprobación (17/11)

**1. Tope de rondas de XGBoost en la referencia: 500 → 1.000** (`config/experiment.yaml`, `reference.xgb.max_rounds`), como se pidió al aprobar. Se volvió a correr solo XGBoost; RF no se tocó.

| Tarea | Modelo | Tope | `best_iteration` | ¿Cortó el early stopping? | F1 macro prueba | Accuracy prueba |
|---|---|---:|---:|---|---:|---:|
| Binaria | XGBoost | 500 | 485 | No (llegó al tope) | 0,9930 | 0,9958 |
| Binaria | XGBoost | 1.000 | 675 | Sí | 0,9931 | 0,9959 |
| Multiclase | XGBoost | 500 | 390 | Sí | 0,9621 | 0,9955 |
| Multiclase | XGBoost | 1.000 | 390 | Sí | 0,9621 | 0,9955 |

En la binaria, la mejora por subir el tope es mínima (F1 +0,0002). En la multiclase, el resultado es idéntico, como se esperaba: el early stopping ya cortaba antes de 500. El registro ahora guarda `early_stopping_fired`.

**2. Error encontrado y corregido: XGBoost de referencia corría con 1 hilo.** La CLI limita OpenMP/BLAS a 1 hilo al arrancar (P10, correcto para la grilla), y eso también aplicaba a `reference`. RF paraleliza con joblib y sí usó 7 hilos; XGBoost usa OpenMP y quedó en 1, mientras el registro decía `n_jobs = 7`. Ahora `reference` fija el límite de hilos en `reference.n_jobs`, con una prueba que lo cubre. Se volvió a correr XGBoost en **las dos tareas** (también la multiclase, para que su registro no declare 7 hilos falsos). **Las métricas no cambiaron** (`hist` es determinista con varios hilos); solo cambian los tiempos:

| Tarea | Modelo | Entrenamiento con 1 hilo (s) | Entrenamiento con 7 hilos (s) |
|---|---|---:|---:|
| Binaria | XGBoost | 197 (tope 1.000) | 73 |
| Multiclase | XGBoost | 787 (tope 500) | 311 |

La grilla principal no se ve afectada: ahí cada modelo debe entrenar con 1 hilo, y así fue.

**3.** La CLI acepta `--task` y `--model` para la referencia, y solo reemplaza las filas correspondientes de `results/referencia_pool_completo.csv`.

## Comandos para probarlo

```bash
make grid-status      # 140/140, sin fallas
make grid-summary     # regenera results/resumen_grilla_f1.csv y resumen_grilla_tiempos.csv
make reference        # ≈ 12 min, 7 hilos; regenera results/referencia_pool_completo.csv
uv run --project experiment python -m risqit_exp reference --task binary --model xgb   # solo un par
make test             # suite completa
```
