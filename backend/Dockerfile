FROM eclipse-temurin:21-jdk AS build
WORKDIR /app

# 의존성 레이어를 먼저 받아 두면 소스만 바뀔 때 빌드가 빨라진다
COPY gradlew settings.gradle build.gradle ./
COPY gradle gradle
# Windows 에서 CRLF 로 체크아웃된 gradlew 도 돌아가게
RUN sed -i 's/\r$//' gradlew && chmod +x gradlew && ./gradlew --no-daemon dependencies > /dev/null

COPY src src
RUN ./gradlew --no-daemon bootJar -x test

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /app/build/libs/*.jar app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "app.jar"]
