pipeline {
    agent any

    environment {
        APP_IMAGE = "hvardhan21/log-alerting-pipeline"
        DASHBOARD_IMAGE = "hvardhan21/log-alerting-pipeline-dashboard"
        // A new tag for every build, so a deploy always knows exactly which version it runs
        TAG = "${BUILD_NUMBER}"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Test') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install -q -r requirements-dev.txt
                    pytest
                '''
            }
        }

        stage('Build images') {
            steps {
                sh 'docker build -t $APP_IMAGE:$TAG .'
                sh 'docker build -t $DASHBOARD_IMAGE:$TAG dashboard'
            }
        }

        stage('Push to Docker Hub') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-credentials',
                    usernameVariable: 'DOCKER_USER',
                    passwordVariable: 'DOCKER_PASS'
                )]) {
                    sh '''
                        echo "$DOCKER_PASS" | docker login -u "$DOCKER_USER" --password-stdin
                        docker push $APP_IMAGE:$TAG
                        docker push $DASHBOARD_IMAGE:$TAG
                    '''
                }
            }
        }

        // The deploy stage comes back once Terraform creates the new server
    }

    post {
        always {
            sh 'docker logout || true'
        }
    }
}
