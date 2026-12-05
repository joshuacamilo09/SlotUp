# SlotUp

## 1. Título do projeto
SlotUp: plataforma distribuída de reservas para complexos empresariais

## 2. Ano letivo
2026/2027

## 3. Semestre
5.º semestre

## 4. Curso(s) envolvido(s)
Licenciatura em Engenharia Informática

## 5. Unidade(s) curricular(es)
Projeto de Desenvolvimento de Software (com integração de Sistemas Distribuídos, Inteligência Artificial, Segurança e Engenharia de Software)

## 6. Docente(s)
- Miguel Boavida
- Pedro Rosa
- Rui Ramos
- Sérgio Nunes
- Samuel Gomes

## 7. Identificação dos estudantes
Grupo 4 (turma D02)

| Nome completo | Número de estudante | Curso | Ano curricular | Contacto institucional |
|---|---|---|---|---|
| Gabriel Rezende | 20240343 | Licenciatura em Engenharia Informática | 3.º ano |
| Dário Bandanhe | 20241751 | Licenciatura em Engenharia Informática | 3.º ano | 
| Edmilson Tudo | 20241542 | Licenciatura em Engenharia Informática | 3.º ano | 
| Joshua Camilo | 20240716 | Licenciatura em Engenharia Informática | 3.º ano |

## 8. Palavras-chave
reservas; sistemas distribuídos; microsserviços; Problema de Satisfação de Restrições (CSP); autenticação de dois fatores (2FA); tolerância a falhas; replicação; failover; observabilidade; Docker; Kubernetes; Python

## 9. Tecnologias utilizadas
Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL, CloudNativePG, HTML, CSS, JavaScript, Nginx, Docker, Docker Compose, Kubernetes (kind), HTTPS (TLS), JWT, TOTP (pyotp), Argon2, AES-GCM, SMTP, Prometheus, Grafana, Loki, Pytest, K6, GitHub, GitHub Actions, ClickUp

## 10. Resumo curto
O SlotUp é uma plataforma web distribuída de reservas para complexos empresariais, que reúne num único sistema a gestão de coworking, estacionamento e desporto (personal trainer e quadra de padel). Assenta num núcleo de reservas genérico e extensível, com fila de espera, notificações por email e dois perfis, administrador e utilizador, com acesso protegido por autenticação de dois fatores e um registo de auditoria das ações sensíveis. Um componente de Inteligência Artificial, baseado num Problema de Satisfação de Restrições (CSP), planeia várias reservas interdependentes de uma só vez, explica porque um plano não é possível e sugere alternativas quando um horário está ocupado. O sistema é composto por três microsserviços em Python, que correm em Kubernetes, em dois servidores, com duas réplicas de cada serviço, base de dados PostgreSQL com réplica síncrona e failover automático, e monitorização com Prometheus, Grafana e Loki. Testes de carga e de falha mostraram que nenhuma reserva é duplicada e que o sistema recupera sozinho quando um serviço ou um servidor falha.

## 11. Repositório
https://github.com/joshuacamilo09/SlotUp