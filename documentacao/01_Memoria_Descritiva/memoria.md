# Memória Descritiva: SlotUp

## 1. Identificação

- **Nome do projeto:** SlotUp: plataforma distribuída de reservas para complexos empresariais
- **Ano letivo:** 2026/2027
- **Semestre:** 5.º semestre
- **Unidade(s) curricular(es):** Projeto de Desenvolvimento de Software (com integração de Sistemas Distribuídos, Inteligência Artificial, Segurança e Engenharia de Software)
- **Docente(s):** Miguel Boavida, Pedro Rosa, Rui Ramos, Sérgio Nunes e Samuel Gomes
- **Grupo:** Grupo 4 (turma D02): Gabriel Rezende, Dário Bandanhe, Edmilson Tudo e Joshua Camilo

## 2. Resumo

**SlotUp: plataforma distribuída de reservas para complexos empresariais**

O SlotUp é uma plataforma web de reservas para complexos empresariais, que reúne num único sistema a gestão de vários recursos e serviços partilhados. Num complexo, cada espaço ou serviço tende a ter o seu próprio processo de reserva, muitas vezes manual e disperso, sem uma visão global. O SlotUp responde a este problema com uma solução centralizada, segura e tolerante a falhas.

A plataforma abrange três categorias: coworking (mesas e salas de reunião), estacionamento e desporto (sessões com personal trainer e quadra de padel). Todas partilham a mesma lógica essencial (um recurso, um intervalo de tempo e um utilizador), pelo que o sistema assenta num núcleo de reservas genérico e extensível: novas categorias e recursos são criados pelo administrador, sem alterar o código. Quando um recurso está ocupado, o utilizador pode entrar numa fila de espera e, se uma reserva for cancelada, a vaga é oferecida ao primeiro da fila, que tem quinze minutos para a aceitar. As reservas, os cancelamentos, as entradas na fila e as vagas oferecidas são comunicados por email.

A segurança é um pilar do projeto. O acesso é protegido por autenticação de dois fatores (2FA) obrigatória, as palavras-passe nunca são guardadas em claro e o segredo do 2FA é cifrado. As contas são bloqueadas após várias tentativas falhadas, e as ações sensíveis ficam num registo de auditoria que não pode ser alterado nem apagado. A gestão de permissões foi simplificada em dois papéis: administrador e utilizador.

Na vertente de Inteligência Artificial, o SlotUp recorre a um Problema de Satisfação de Restrições (CSP) na funcionalidade "Planear o meu dia": o utilizador indica as atividades que pretende e o sistema procura uma combinação de recursos e horários que respeita todas as regras do complexo, com backtracking, forward checking e a heurística MRV. Quando não há solução, o sistema explica o que a impede, e quando um horário já está ocupado, sugere alternativas. O plano é confirmado numa única transação: ou ficam todas as reservas, ou nenhuma.

Do ponto de vista técnico, o SlotUp é um sistema distribuído desenvolvido em Python e organizado em três microsserviços (autenticação, reservas e planeamento), que correm em contentores Docker orquestrados com Kubernetes, num cluster com dois servidores. Cada serviço tem duas réplicas, uma em cada servidor, e a base de dados PostgreSQL tem um primário e uma réplica síncrona, com failover automático. A consistência das reservas simultâneas é garantida pela própria base de dados, e o sistema é acompanhado por métricas, painéis e registos centralizados. Os testes de carga e de falha mostraram que nenhuma reserva é duplicada e que o sistema recupera sozinho quando um serviço ou um servidor falha.

O projeto integra conhecimentos de Sistemas Distribuídos, Segurança, Engenharia de Software e Inteligência Artificial.

## 3. Contexto

### 3.1 Problema abordado

O problema central é a organização de várias reservas interdependentes sobre recursos limitados. Num complexo empresarial, cada serviço costuma ter o seu próprio processo de reserva, sem qualquer ligação aos restantes. Um utilizador que queira, no mesmo dia, estacionar, trabalhar e praticar desporto tem de escolher um recurso e um horário para cada serviço separadamente, de forma a que as escolhas sejam compatíveis entre si (por exemplo, a sessão de desporto não pode sobrepor-se ao período de trabalho).

Daqui resultam quatro problemas concretos:

- **Explosão combinatória:** o número de combinações cresce rapidamente com o número de serviços e de horários. Com 10 recursos e 12 horários possíveis por serviço, cada serviço oferece 120 opções, e três serviços em conjunto geram 120³, ou seja, mais de 1,7 milhões de combinações. Para um utilizador, a escolha manual é inviável, e mesmo a procura exaustiva automática deixa de ser eficiente à medida que se acrescentam serviços, recursos e restrições.
- **Interdependência entre reservas:** as reservas de um mesmo utilizador não são independentes. Se uma delas falhar, as restantes podem deixar de fazer sentido. Sem um mecanismo que as trate em conjunto, o utilizador fica com reservas parciais, como um lugar de estacionamento sem sala de trabalho.
- **Falta de explicação em caso de falha:** quando não existe solução, o utilizador recebe apenas uma recusa, sem saber o que impede a reserva nem que alteração (outro horário, outro recurso) permitiria avançar.
- **Concorrência:** a disponibilidade pode mudar entre a sugestão e a confirmação, porque outros utilizadores estão a reservar ao mesmo tempo. Sem controlo adequado, isso leva a sugestões que já não são válidas ou, no pior caso, a reservas duplicadas sobre o mesmo recurso.

Estes problemas mostram a necessidade de uma solução que procure combinações válidas de forma automática, justifique o resultado e garanta a consistência das reservas perante acessos concorrentes, mesmo quando parte do sistema falha.

### 3.2 Motivação

Com a adoção crescente de modelos de trabalho híbridos, os complexos empresariais passaram a oferecer no mesmo espaço serviços muito variados: postos de trabalho, estacionamento e atividades desportivas. Na prática, cada serviço funciona como o seu próprio sistema de reservas. Isto tem dois efeitos:

- **Para o utilizador:** tem de consultar várias plataformas e coordenar manualmente horários que dependem uns dos outros.
- **Para o gestor do complexo:** não existe uma visão unificada da ocupação dos recursos.

A motivação do projeto é responder a esta fragmentação com uma plataforma única, que simplifique a experiência do utilizador, se mantenha disponível perante falhas e permita ao complexo crescer, acrescentando novos serviços sem redesenhar o sistema.

### 3.3 Objetivos

**Objetivo geral:** desenvolver uma plataforma web distribuída e tolerante a falhas para a gestão de reservas num complexo empresarial, unificando num único sistema as três categorias de recursos (coworking, estacionamento e desporto) e apoiando o utilizador no planeamento de várias reservas interdependentes.

**Objetivos específicos:**

1. **Planeamento com IA:** integrar um componente baseado em CSP que planeie várias reservas em simultâneo, recorrendo a backtracking, forward checking e à heurística MRV (Minimum Remaining Values).
2. **Explicação de falhas:** quando não existir solução, indicar o que impede a reserva e sugerir alternativas, como outro horário ou outro recurso.
3. **Consistência e concorrência:** confirmar as reservas através de transações na base de dados, sem reservas duplicadas, mesmo com muitos pedidos simultâneos e com várias réplicas dos serviços.
4. **Segurança:** proteger o acesso com autenticação de dois fatores, proteger os dados guardados e registar as ações sensíveis num registo de auditoria.
5. **Infraestrutura distribuída:** executar os serviços em contentores Docker, orquestrados com Kubernetes em dois servidores, com a base de dados replicada e failover automático.
6. **Observabilidade:** acompanhar o estado do sistema com métricas, painéis e registos centralizados, e demonstrar a tolerância a falhas com testes de carga e de falha.
7. **Extensibilidade:** permitir acrescentar novas categorias e recursos sem redesenhar o sistema.

## 4. Processo

### 4.1 Metodologia utilizada

Usámos uma **metodologia ágil**, como visto na unidade curricular de Engenharia de Software. Em vez de planear tudo no início e só testar no fim, trabalhámos em ciclos curtos (sprints) e fomos melhorando o projeto aos poucos. Assim, os problemas foram descobertos cedo, quando ainda era fácil corrigi-los.

Em concreto, usámos uma versão simplificada do **Scrum**, combinada com um quadro **Kanban**:

- **Sprints curtos:** o backend foi desenvolvido em nove sprints. No início de cada sprint, o grupo escolhia as tarefas e, no fim, mostrava o que ficou pronto.
- **Backlog:** a lista de tudo o que falta fazer, escrita como tarefas no ClickUp.
- **Quadro Kanban:** no ClickUp, com as colunas A fazer, Em curso, Em revisão e Feito.
- **Reunião semanal:** para planear e rever o trabalho e decidir em conjunto as questões com impacto em várias áreas.
- **Três entregas com demonstração:** a primeira com a análise e o desenho, a segunda com um sistema distribuído a funcionar (failover entre dois servidores) e a terceira com o sistema completo.

Para o código, combinámos as seguintes regras de trabalho:

- Cada sprint e cada tarefa tem a sua própria branch, e cada sprint nasce da anterior, já testada.
- O trabalho de cada elemento é revisto e testado por outro antes de ser integrado.
- Os commits são pequenos e com mensagens claras.
- Uma tarefa só está "Feita" quando os testes passam e a documentação está atualizada. Nas tarefas de infraestrutura, também tem de ter sido testada com uma falha provocada de propósito.

### 4.2 Ferramentas utilizadas

- **Organização e colaboração:** GitHub (repositório e revisão do código) e ClickUp (backlog e quadro Kanban)
- **Desenvolvimento:** VS Code, Docker Desktop, Docker Compose (ambiente de desenvolvimento) e kind (cluster Kubernetes local)
- **Construção e publicação das imagens:** GitHub Actions e GitHub Container Registry
- **Gestão e inspeção:** Headlamp (estado do cluster Kubernetes), DataGrip (base de dados) e Swagger (documentação interativa das APIs)
- **Testes:** Pytest (testes automáticos), K6 (testes de carga) e Mailpit (servidor de email de teste)
- **Monitorização:** Prometheus, Grafana e Loki
- **Documentação e design:** Draw.io (diagramas)

### 4.3 Tecnologias utilizadas

- **Backend:** Python, FastAPI, SQLAlchemy e Alembic (migrações da base de dados)
- **Base de dados:** PostgreSQL, com o operador CloudNativePG no Kubernetes
- **Frontend:** HTML, CSS e JavaScript, servidos pelo Nginx
- **Contentores e orquestração:** Docker e Kubernetes
- **Segurança:** TOTP (pyotp) para o 2FA, JWT (RS256), Argon2, AES-256-GCM e HTTPS com TLS
- **Inteligência Artificial:** algoritmo CSP próprio, num microsserviço dedicado
- **Notificações:** envio de email por SMTP (Gmail na demonstração e Mailpit em desenvolvimento)
- **Observabilidade:** Prometheus (métricas), Grafana (painéis), Loki e Alloy (registos centralizados)

### 4.4 Estrutura da equipa

O grupo tem 4 elementos. Cada área do projeto tem um responsável, que coordena as decisões técnicas dessa área e responde por ela perante o grupo. No entanto, todos os elementos participam em todas as áreas: cada um escreve a documentação da sua parte, contribui para as restantes e revê o trabalho dos colegas.

| Elemento | Área | Responsável por | Apoio |
|---|---|---|---|
| Gabriel | Infraestrutura, Sistemas Distribuídos e IA | Docker, réplicas, testes de falha, observabilidade, algoritmo CSP e integração das branches | Joshua |
| Joshua | Backend, domínio e Kubernetes | Regras das reservas, API, fila de espera, emails e cluster Kubernetes | Gabriel |
| Dário | Segurança | Autenticação, 2FA e proteção dos dados | Edmilson |
| Edmilson | Frontend | Interface web | Dário |

Ao longo do projeto, a divisão foi ajustada às necessidades: o Gabriel assumiu o algoritmo CSP e a última sprint (monitorização, registos, testes de carga e de falha e backup), o Joshua implementou o cluster Kubernetes e o reforço da segurança das contas, e a interface foi construída em conjunto, por exemplo com o ecrã "Planear o meu dia" feito pelo Dário e o detalhe de recurso pelo Edmilson. As decisões que afetam várias áreas foram sempre tomadas em conjunto.

## 5. Resultados

### 5.1 Descrição da solução desenvolvida

O SlotUp é composto por três microsserviços, cada um com uma responsabilidade bem definida, e por uma interface web servida pelo Nginx.

| Microsserviço | Responsabilidade | Base de dados |
|---|---|---|
| **Auth** | Contas de utilizador, papéis (administrador e utilizador), login com 2FA, emissão do token de acesso e registo de auditoria | `auth_db` |
| **Booking** | Categorias, recursos, disponibilidade, reservas, fila de espera, planeamento do dia e notificações por email (com um worker em segundo plano) | `booking_db` |
| **Scheduling** | Planeamento automático com o CSP e sugestão de alternativas. É interno: só o Booking o chama | Sem base de dados |

<!-- figura-arquitetura -->

**Infraestrutura distribuída.** O sistema corre num cluster Kubernetes com um nó de controlo e dois servidores. Cada serviço (o frontend, o Auth, o Booking, o worker de emails e o Scheduling) tem duas réplicas, uma em cada servidor, de forma que a falha de um servidor nunca leva todas as réplicas de um serviço. O Nginx do frontend é a única porta de entrada, com HTTPS: serve o site e encaminha os pedidos para as réplicas que estão a responder. A base de dados PostgreSQL, gerida pelo CloudNativePG, tem um primário num servidor e uma réplica no outro, com replicação síncrona: uma reserva só é confirmada quando a réplica também a tem. Se o primário falhar, a réplica é promovida automaticamente, sem perda de dados. As migrações da base de dados correm uma única vez, antes dos serviços, e as verificações de saúde retiram do tráfego as réplicas com problemas.

**Planeamento com IA.** No ecrã "Planear o meu dia", o utilizador indica as atividades pretendidas (tipo de recurso, duração, número de pessoas e horário preferido). O Booking reúne os recursos, os horários de funcionamento e a ocupação, e envia o pedido ao Scheduling, que executa o CSP:

1. Cada atividade é uma variável, e o seu domínio são os pares recurso e horário possíveis.
2. As restrições são módulos independentes, cada um com uma identificação e uma mensagem própria: horário de funcionamento, duração mínima e máxima de cada recurso, intervalo entre reservas, capacidade, recurso livre, sem sobreposição entre atividades e uma vaga de estacionamento por dia.
3. A procura usa backtracking com forward checking e a heurística MRV, e escolhe, entre as soluções válidas, a que melhor respeita as preferências (o horário preferido e os recursos que a pessoa costuma usar).
4. Se não houver solução, o CSP indica a restrição que a impede, e o ecrã mostra-a ao utilizador.
5. O utilizador confirma o plano, e o Booking grava todas as reservas numa única transação. Se algum horário tiver sido ocupado entretanto, nada é gravado e o utilizador gera o plano de novo.

Numa reserva direta, quando o horário já está ocupado, o Booking pede ao Scheduling até três alternativas (outro horário ou outro recurso) e mostra-as na resposta.

**Consistência perante concorrência.** Quem impede as reservas duplicadas é a própria base de dados, através de uma restrição de exclusão sobre os intervalos de tempo de cada recurso. Antes de gravar, os pedidos para o mesmo recurso entram numa fila na base de dados, o que evita bloqueios entre pedidos simultâneos. Assim, o resultado é sempre correto, com uma ou com várias réplicas do serviço.

**Notificações.** Os pedidos de email são gravados na mesma transação da ação (padrão outbox), e um worker envia-os por SMTP, com novas tentativas em caso de falha. Com dois workers, cada email é enviado uma única vez.

**Observabilidade.** Cada pedido recebe um código único na entrada, que acompanha o pedido por todos os serviços, aparece em todos os registos e é mostrado ao utilizador em caso de erro. Assim, o suporte consegue encontrar o que aconteceu a partir do código que o cliente indica. O Prometheus recolhe as métricas de todas as réplicas e da base de dados, o Grafana mostra-as num painel (pedidos, erros e latência por serviço e por servidor, estado da base de dados e eventos de segurança), e o Loki guarda os registos de todos os serviços durante três dias, pesquisáveis num único sítio.

**Cópias de segurança.** Todos os dias é feita uma cópia das duas bases de dados, guardada fora dos servidores da base de dados durante sete dias. A reposição a partir dessa cópia foi testada.

### 5.2 Funcionalidades principais

**Requisitos funcionais**

| Funcionalidade | Descrição | Estado final |
|---|---|---|
| **Gestão de utilizadores e autenticação** | Criação e gestão de contas com dois perfis, administrador e utilizador, e acesso protegido por autenticação de dois fatores (2FA). | **Implementado.** Registo, login com 2FA obrigatório, bloqueio após 5 tentativas falhadas, troca de palavra-passe, recuperação com código entregue pelo administrador e reposição do 2FA. |
| **Consulta de recursos e disponibilidade** | O utilizador consulta os recursos do complexo e a sua disponibilidade para uma data, identificando os horários livres antes de reservar. | **Implementado.** Com os limites de duração de cada recurso visíveis antes de reservar. |
| **Gestão de reservas** | O utilizador cria, consulta e cancela as suas reservas. Cada reserva fica associada ao respetivo utilizador. | **Implementado.** Para mudar uma reserva, o utilizador cancela-a e cria outra. |
| **Categorias de reserva** | Coworking (mesas e salas), estacionamento e desporto (personal trainer e quadra de padel). | **Implementado.** Cada personal trainer é um recurso próprio. Limite de uma vaga de estacionamento por pessoa e por dia. |
| **Prevenção de conflitos e reservas duplicadas** | O sistema impede que o mesmo recurso seja reservado duas vezes para o mesmo período. | **Implementado.** Garantido pela base de dados e validado com testes de carga. |
| **Planeamento automático com IA** | O utilizador escolhe várias atividades e o CSP procura uma combinação de recursos e horários que respeita as regras. | **Implementado.** "Planear o meu dia", com confirmação de tudo ou nada. |
| **Explicação de falhas e sugestão de alternativas** | Quando não há combinação válida, o sistema indica o que impede a reserva e sugere alternativas. | **Implementado.** A restrição que falhou é mostrada no plano, e as reservas em conflito recebem até três sugestões. |
| **Fila de espera** | Num recurso ocupado, o utilizador entra na fila. Se uma reserva for cancelada, a vaga é oferecida ao primeiro, que tem 15 minutos para a aceitar. | **Implementado.** As ofertas não aceites expiram sozinhas e passam ao seguinte. |
| **Notificações por email** | Email ao fazer uma reserva, ao cancelá-la, ao entrar na fila e quando abre uma vaga. | **Implementado.** Envio por SMTP, com novas tentativas em caso de falha. |
| **Funcionalidades do administrador** | Gestão de utilizadores, categorias, recursos e reservas, com um painel administrativo. | **Implementado.** Inclui as regras de cada recurso (duração mínima e máxima e intervalo entre reservas) e a consulta do registo de auditoria. |
| **Histórico de reservas** | O utilizador consulta as suas reservas anteriores e futuras. | **Implementado.** |

**Requisitos não funcionais**

| Característica | Descrição | Estado final |
|---|---|---|
| **Arquitetura orientada a serviços** | Vários microsserviços, entre os quais um dedicado ao CSP, em contentores Docker orquestrados com Kubernetes. | **Implementado.** Três microsserviços num cluster Kubernetes com dois servidores. |
| **Segurança da plataforma** | HTTPS, autenticação com 2FA e registo de auditoria das ações relevantes. | **Implementado.** HTTPS, 2FA, palavras-passe com Argon2, segredo do 2FA cifrado com AES-256-GCM, tokens assinados (RS256), bloqueio de contas e registo de auditoria que não pode ser alterado. |
| **Consistência e concorrência** | Reservas confirmadas através de transações, consistentes perante pedidos simultâneos. | **Implementado.** Em 20 pedidos simultâneos para o mesmo horário, só um é aceite. |
| **Replicação dos dados** | A base de dados é replicada, para que uma falha isolada não comprometa o sistema. | **Implementado.** Primário e réplica síncrona em servidores diferentes, com failover automático e cópias de segurança diárias. |
| **Tolerância a falhas** | O sistema deteta falhas e recupera automaticamente, demonstrado com testes de falha. | **Implementado.** Testado com a queda de réplicas, de serviços inteiros, do primário da base de dados e de um servidor. |
| **Monitorização e estado do sistema** | Visão geral do estado dos serviços e dos recursos. | **Implementado.** Métricas, painel do Grafana e registos centralizados no Loki. |
| **Desempenho** | Respostas rápidas com vários utilizadores em simultâneo. | **Implementado.** Com 30 utilizadores simultâneos, 95% dos pedidos responderam em menos de 40 ms, sem erros. |
| **Extensibilidade** | Novas categorias de serviço sem redesenhar o sistema. | **Implementado.** Categorias e recursos genéricos, criados pelo administrador. |

**Extras e trabalho futuro**

| Funcionalidade | Descrição |
|---|---|
| **Código QR para reservas** | Associação de um código QR a cada reserva, para facilitar a sua apresentação no local. |
| **Exportação de reservas** | Exportação da lista de reservas do utilizador num formato externo. |
| **Estatísticas de utilização** | Indicadores sobre a ocupação dos recursos, para apoiar a gestão do complexo. |
| **Sistema de favoritos** | Marcação explícita de recursos preferidos. Hoje, o planeamento já dá preferência aos recursos que a pessoa costuma usar. |

### 5.3 Contributos relevantes

- **Plataforma única para serviços heterogéneos:** o núcleo de reservas genérico trata coworking, estacionamento e desporto com as mesmas regras, e o administrador acrescenta categorias e recursos sem alterar o código.
- **Planeamento conjunto de reservas interdependentes:** o CSP planeia várias atividades de uma vez, escolhe a solução que melhor respeita as preferências e confirma tudo numa única transação, sem deixar reservas parciais.
- **Explicação de falhas:** em vez de uma simples recusa, o utilizador sabe que regra impede o plano e recebe alternativas quando um horário está ocupado.
- **Consistência garantida pela base de dados:** nenhuma reserva duplicada, mesmo com várias réplicas e muitos pedidos simultâneos, validado com testes automáticos e de carga.
- **Arquitetura distribuída tolerante a falhas:** dois servidores com réplicas de todos os serviços, base de dados com réplica síncrona e failover automático, demonstrados com testes de falha.
- **Segurança e rastreabilidade:** 2FA obrigatório, dados sensíveis protegidos e um registo de auditoria que, com o código de cada pedido, permite responder a "quem fez o quê, quando e de onde".
- **Observabilidade:** métricas, painéis e registos centralizados mostram o estado do sistema e o efeito de cada falha.

## 6. Reflexão

### 6.1 Lições aprendidas

- **Definir e reduzir o âmbito cedo:** após a conversa com os docentes, o âmbito foi simplificado (o restaurante saiu e o ginásio e a quadra de padel passaram a formar uma só categoria), o que tornou o projeto realista para o tempo disponível.
- **Ter uma arquitetura de referência única:** a divisão em serviços foi revista até ficar alinhada com o diagrama de distribuição. Desde então, qualquer alteração que o afetasse foi comunicada e confirmada antes de ser feita.
- **Deixar a base de dados decidir a concorrência:** as regras de consistência ficaram na base de dados, e não no código, por isso continuaram corretas quando os serviços passaram a ter várias réplicas. Os testes de concorrência revelaram ainda bloqueios entre pedidos simultâneos, que foram corrigidos com uma fila por recurso.
- **Integrar cedo o trabalho em paralelo:** algumas sprints foram desenvolvidas em paralelo, a partir de versões diferentes do código, e a sua integração exigiu ajustes e novos testes. Cada sprint passou a nascer da anterior, já integrada.
- **Fixar as versões de todas as dependências:** uma biblioteca indireta mudou de versão sozinha e impediu os serviços de arrancar. Fixar apenas as dependências diretas não chega.
- **Isolar o ambiente de testes:** os testes e o worker de emails partilhavam a mesma base de dados e interferiam entre si. Uma base de dados só para os testes tornou os resultados estáveis.
- **A réplica não é uma cópia de segurança:** a réplica copia também os erros, como um registo apagado por engano. Por isso, foram acrescentadas cópias de segurança diárias.
- **Tornar as falhas visíveis:** sem métricas e registos centralizados, era difícil saber o que acontecia durante uma falha. O código de cada pedido e o painel do Grafana passaram a mostrá-lo.
- **Adaptar a infraestrutura às condições reais:** sem uma subscrição gratuita na nuvem, o Kubernetes foi executado localmente (kind), com o acordo dos docentes, mantendo os mesmos manifestos que funcionariam na nuvem.

### 6.2 Limitações

- O cluster Kubernetes corre num único computador (kind): os dois servidores são simulados, e a falha do próprio computador para todo o sistema.
- Quando falha o servidor onde está o primário da base de dados, o sistema fica indisponível durante cerca de um minuto, o tempo que o Kubernetes demora a dar o servidor como caído. Depois, a réplica é promovida, sem perda de dados.
- O HTTPS usa um certificado local (`localhost`), sem um domínio público.
- Após uma troca de palavra-passe, o serviço de reservas aceita o token antigo até este expirar (no máximo 30 minutos).
- As cópias de segurança ficam no mesmo computador do cluster, e o histórico das métricas perde-se quando o cluster é desligado.
- Os segredos do Kubernetes não são cifrados em repouso no cluster local.
- O bloqueio após tentativas falhadas é feito por conta, sem limite de pedidos por endereço IP.
- Todos os recursos são exclusivos: não há aulas com vários lugares, e a disponibilidade conjunta do personal trainer e do espaço não é considerada.
- Não existe edição de reservas (cancela-se e cria-se outra), nem reservas recorrentes ou check-in/check-out.
- A plataforma é exclusivamente web, e a gestão de permissões limita-se a dois papéis.

### 6.3 Trabalho futuro

- Migrar o cluster para a nuvem (por exemplo, Azure Kubernetes Service), com um domínio público e certificados Let's Encrypt.
- Guardar as cópias de segurança e as métricas num armazenamento persistente e externo, com cópias contínuas da base de dados.
- Reforçar a segurança: limite de pedidos por IP, políticas de rede entre os serviços, cifra dos segredos em repouso e revogação imediata dos tokens também no serviço de reservas.
- Correr os testes automaticamente a cada alteração (integração contínua) e fixar todas as dependências num ficheiro de versões.
- Horários de reserva específicos para cada categoria (blocos fixos), edição de reservas e reservas recorrentes.
- As funcionalidades extra identificadas: código QR, exportação de reservas, estatísticas de utilização e favoritos explícitos.