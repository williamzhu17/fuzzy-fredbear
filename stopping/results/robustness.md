| Policy | mean excess regret | worst excess | worst cell | cells within 1 edge of best |
| bayes-xv-voi | 1.6 | 9.9 | libtiff/p2-a @ 10s | 30/60 |
| bayes-xv-myopic | 2.2 | 17.0 | libtiff/p2-a @ 30s | 37/60 |
| bayes-flat-voi | 2.7 | 27.0 | libtiff/p2-a @ 30s | 36/60 |
| plateau-tuned | 3.0 | 11.2 | libxml2/c2long-small @ 120s | 19/60 |
| rate-tuned | 3.1 | 30.5 | libtiff/p2-a @ 30s | 22/60 |
| bayes-xvnaive-voi | 3.6 | 52.2 | libxml2/c2long-small @ 30s | 39/60 |
| bayes-xvnaive-myopic | 3.6 | 51.4 | libxml2/c2long-small @ 30s | 40/60 |
| fixed-tuned | 3.8 | 55.9 | libxml2/c2long-small @ 30s | 43/60 |
| bayes-flat-myopic | 5.2 | 53.0 | libtiff/p2-a @ 30s | 31/60 |
| prior-plan | 6.5 | 71.9 | libxml2/c2long-small @ 30s | 38/60 |
| full | 24.0 | 347.0 | libxml2/c2long-small @ 10s | 36/60 |


1 edge = 30s: mean regret per run
| Group | n | full | fixed-tuned | rate-tuned | bayes-flat-voi | bayes-xvnaive-voi | bayes-xv-voi |
|---|---|---|---|---|---|---|---|
| libpng/p1 | 72 | 23.9 | 1.6 | **1.5** | 3.4 | 1.9 | 1.9 |
| libtiff/p2-a | 72 | **3.3** | 8.4 | 33.8 | 30.3 | 8.4 | 12.5 |
| libtiff/p2-b | 72 | 6.1 | **2.5** | 6.7 | 20.6 | 4.7 | 11.1 |
| libxml2/c1-big | 71 | **2.3** | **2.3** | 3.6 | 7.6 | 3.5 | 3.4 |
| libxml2/c1-chain | 288 | 12.5 | 4.8 | 6.2 | 6.0 | **4.7** | 5.9 |
| libxml2/c1-small | 72 | 7.0 | 7.0 | 7.6 | 13.0 | **5.8** | 10.0 |
| libxml2/c2-big | 24 | 4.7 | 4.7 | 5.2 | 6.8 | **4.6** | 5.3 |
| libxml2/c2-small | 24 | 11.7 | 11.7 | 8.7 | **4.2** | 8.5 | 5.8 |
| libxml2/c2long-big | 23 | 92.8 | 37.4 | 8.7 | **3.8** | 31.2 | 5.6 |
| libxml2/c2long-small | 24 | 108.0 | 56.3 | 17.0 | **0.8** | 52.6 | 3.2 |

1 edge = 60s: mean regret per run
| Group | n | full | fixed-tuned | rate-tuned | bayes-flat-voi | bayes-xvnaive-voi | bayes-xv-voi |
|---|---|---|---|---|---|---|---|
| libpng/p1 | 72 | 10.4 | 2.9 | **2.0** | 3.2 | 2.5 | 2.8 |
| libtiff/p2-a | 72 | **1.0** | **1.0** | 19.6 | 20.8 | 8.5 | 8.7 |
| libtiff/p2-b | 72 | **1.9** | 3.7 | 6.8 | 14.1 | 3.6 | 5.0 |
| libxml2/c1-big | 71 | **0.6** | **0.6** | 0.6 | 1.2 | **0.6** | 0.6 |
| libxml2/c1-chain | 288 | 3.5 | **3.4** | 7.4 | 7.5 | 4.5 | 5.9 |
| libxml2/c1-small | 72 | **1.7** | **1.7** | 4.5 | 10.9 | 2.1 | 4.3 |
| libxml2/c2-big | 24 | 1.3 | 1.3 | **1.3** | 1.3 | 1.3 | 1.3 |
| libxml2/c2-small | 24 | 3.1 | 3.1 | **2.9** | 6.2 | 3.1 | 2.9 |
| libxml2/c2long-big | 23 | 37.6 | 32.8 | 4.1 | **3.4** | 23.9 | 4.9 |
| libxml2/c2long-small | 24 | 48.4 | 39.8 | 7.6 | **1.4** | 43.6 | 3.3 |

1 edge = 120s: mean regret per run
| Group | n | full | fixed-tuned | rate-tuned | bayes-flat-voi | bayes-xvnaive-voi | bayes-xv-voi |
|---|---|---|---|---|---|---|---|
| libpng/p1 | 72 | 4.4 | 4.0 | 2.7 | **2.7** | 3.3 | 3.7 |
| libtiff/p2-a | 72 | **0.3** | **0.3** | 9.8 | 9.9 | 2.4 | 4.9 |
| libtiff/p2-b | 72 | **0.6** | 2.1 | 9.0 | 4.2 | 2.1 | 2.1 |
| libxml2/c1-big | 71 | **0.2** | **0.2** | 1.5 | **0.2** | **0.2** | **0.2** |
| libxml2/c1-chain | 288 | **1.0** | 1.0 | 4.3 | 5.1 | 1.4 | 3.1 |
| libxml2/c1-small | 72 | **0.4** | **0.4** | 3.2 | 4.3 | **0.4** | 0.9 |
| libxml2/c2-big | 24 | **0.5** | **0.5** | 1.4 | **0.5** | **0.5** | **0.5** |
| libxml2/c2-small | 24 | **0.9** | **0.9** | 1.0 | 1.5 | **0.9** | **0.9** |
| libxml2/c2long-big | 23 | 13.5 | 13.5 | 3.0 | **2.9** | 11.7 | 3.8 |
| libxml2/c2long-small | 24 | 19.2 | 19.2 | 3.4 | **1.8** | 19.2 | 3.1 |
