// Plain-language help for each metric label (27/11). Shown with the (i) tooltip.

export const METRIC_HELP = {
  accuracy: "Porcentaje del total de flujos que el modelo clasificó bien.",
  recall: "De todos los ataques que hubo, cuántos detectó el modelo.",
  precision: "De todos los flujos que el modelo marcó como ataque, cuántos lo eran de verdad.",
  f1:
    "Combina precisión y exhaustividad en una nota de 0 a 1, que solo es alta si el modelo detecta los ataques y no da falsas alarmas. " +
    "Es la nota en el conjunto de prueba de 10.000 flujos que el modelo nunca vio.",
  // Lab sets are not the 10.000-flow test set: same definition without that sentence.
  f1Lab: "Combina precisión y exhaustividad en una nota de 0 a 1, que solo es alta si el modelo detecta los ataques y no da falsas alarmas.",
  f1Repetitions: "El mismo examen repetido 5 veces con submuestras distintas; si el desvío es chico, el resultado no depende del azar.",
  f1Cv: "Las prácticas durante el entrenamiento (validación cruzada de 5 pliegues), que sirven para elegir la mejor configuración sin usar el conjunto de prueba.",
  aucPr:
    "Además de decir “ataque” o “benigno”, el modelo le pone a cada flujo un puntaje de sospecha. " +
    "Esta nota, de 0 a 1, mide qué tan bien ordena los flujos según ese puntaje, con los ataques primero.",
  trainTotal: "Búsqueda de la mejor configuración en validación cruzada más el ajuste final.",
  inference: "Tiempo que tarda el modelo en clasificar un solo flujo nuevo; importa porque el tráfico se analiza a medida que llega.",
} as const;

export type MetricKey = keyof typeof METRIC_HELP;
