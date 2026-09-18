package com.specpilot.backend.dto;

import com.specpilot.backend.entity.Project;
import java.time.LocalDateTime;

public class ProjectResponse {

    private final Long id;
    private final String name;
    private final String description;
    private final String stack;
    private final int requirements;
    private final int files;
    private final int rate;
    private final String status;
    private final LocalDateTime createdAt;

    public ProjectResponse(Project project) {
        this.id = project.getId();
        this.name = project.getName();
        this.description = project.getDescription();
        this.stack = project.getStack();
        this.requirements = project.getRequirements();
        this.files = project.getFiles();
        this.rate = project.getRate();
        this.status = project.getStatus();
        this.createdAt = project.getCreatedAt();
    }

    public Long getId() {
        return id;
    }

    public String getName() {
        return name;
    }

    public String getDescription() {
        return description;
    }

    public String getStack() {
        return stack;
    }

    public int getRequirements() {
        return requirements;
    }

    public int getFiles() {
        return files;
    }

    public int getRate() {
        return rate;
    }

    public String getStatus() {
        return status;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }
}
