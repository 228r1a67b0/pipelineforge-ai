FROM jenkins/jenkins:lts-jdk21
USER root
RUN apt-get update && apt-get install -y docker.io && rm -rf /var/lib/apt/lists/*
RUN jenkins-plugin-cli --plugins workflow-aggregator pipeline-model-definition docker-workflow git \
    hashicorp-vault-plugin timestamper
USER jenkins
