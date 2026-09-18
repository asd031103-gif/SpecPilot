package com.specpilot.backend.service;

import com.specpilot.backend.dto.ProjectCreateRequest;
import com.specpilot.backend.dto.ProjectResponse;
import com.specpilot.backend.entity.Project;
import com.specpilot.backend.entity.User;
import com.specpilot.backend.repository.ProjectRepository;
import com.specpilot.backend.repository.UserRepository;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.NoSuchElementException;

@Service
public class ProjectService {

    private final ProjectRepository projectRepository;
    private final UserRepository userRepository;

    public ProjectService(ProjectRepository projectRepository, UserRepository userRepository) {
        this.projectRepository = projectRepository;
        this.userRepository = userRepository;
    }

    public List<ProjectResponse> listForOwner(Long ownerId) {
        return projectRepository.findByOwnerIdOrderByCreatedAtDesc(ownerId).stream()
                .map(ProjectResponse::new)
                .toList();
    }

    public ProjectResponse create(Long ownerId, ProjectCreateRequest request) {
        User owner = userRepository.findById(ownerId)
                .orElseThrow(() -> new NoSuchElementException("사용자를 찾을 수 없습니다."));

        Project project = new Project(
                request.getName(),
                request.getDescription(),
                request.getStack(),
                owner
        );

        return new ProjectResponse(projectRepository.save(project));
    }

    public ProjectResponse getForOwner(Long id, Long ownerId) {
        Project project = projectRepository.findByIdAndOwnerId(id, ownerId)
                .orElseThrow(() -> new NoSuchElementException("프로젝트를 찾을 수 없습니다."));

        return new ProjectResponse(project);
    }

    public ProjectResponse update(Long id, Long ownerId, ProjectCreateRequest request) {
        Project project = projectRepository.findByIdAndOwnerId(id, ownerId)
                .orElseThrow(() -> new NoSuchElementException("프로젝트를 찾을 수 없습니다."));

        project.update(request.getName(), request.getDescription(), request.getStack());

        return new ProjectResponse(projectRepository.save(project));
    }

    public void delete(Long id, Long ownerId) {
        Project project = projectRepository.findByIdAndOwnerId(id, ownerId)
                .orElseThrow(() -> new NoSuchElementException("프로젝트를 찾을 수 없습니다."));

        projectRepository.delete(project);
    }
}
