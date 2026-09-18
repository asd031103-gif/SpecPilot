package com.specpilot.backend.service;

import com.specpilot.backend.dto.AuthResponse;
import com.specpilot.backend.dto.LoginRequest;
import com.specpilot.backend.dto.SignupRequest;
import com.specpilot.backend.dto.UserResponse;
import com.specpilot.backend.entity.Session;
import com.specpilot.backend.entity.User;
import com.specpilot.backend.repository.SessionRepository;
import com.specpilot.backend.repository.UserRepository;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.util.UUID;

@Service
public class AuthService {

    private final UserRepository userRepository;
    private final SessionRepository sessionRepository;
    private final PasswordEncoder passwordEncoder;

    public AuthService(
            UserRepository userRepository,
            SessionRepository sessionRepository,
            PasswordEncoder passwordEncoder
    ) {
        this.userRepository = userRepository;
        this.sessionRepository = sessionRepository;
        this.passwordEncoder = passwordEncoder;
    }

    public UserResponse signup(SignupRequest request) {

        if (userRepository.existsByEmail(request.getEmail())) {
            throw new IllegalArgumentException("이미 사용 중인 이메일입니다.");
        }

        String encodedPassword =
                passwordEncoder.encode(request.getPassword());

        User user = new User(
                request.getName(),
                request.getEmail(),
                encodedPassword
        );

        return new UserResponse(userRepository.save(user));
    }

    public AuthResponse login(LoginRequest request) {

        User user = userRepository.findByEmail(request.getEmail())
                .orElseThrow(() -> new IllegalArgumentException("이메일 또는 비밀번호가 올바르지 않습니다."));

        if (!passwordEncoder.matches(request.getPassword(), user.getPassword())) {
            throw new IllegalArgumentException("이메일 또는 비밀번호가 올바르지 않습니다.");
        }

        Session session = new Session(UUID.randomUUID().toString(), user);
        sessionRepository.save(session);

        return new AuthResponse(session.getToken(), new UserResponse(user));
    }

    public void logout(String token) {
        if (token != null) {
            sessionRepository.deleteById(token);
        }
    }
}
