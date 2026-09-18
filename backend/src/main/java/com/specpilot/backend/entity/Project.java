package com.specpilot.backend.entity;

import jakarta.persistence.*;
import java.time.LocalDateTime;

@Entity
@Table(name = "projects")
public class Project {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false)
    private String name;

    @Column(columnDefinition = "text")
    private String description;

    @Column(nullable = false)
    private String stack;

    @Column(nullable = false)
    private int requirements = 0;

    @Column(nullable = false)
    private int files = 0;

    @Column(nullable = false)
    private int rate = 0;

    @Column(nullable = false)
    private String status = "분석 필요";

    @Column(nullable = false)
    private LocalDateTime createdAt;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "owner_id", nullable = false)
    private User owner;

    protected Project() {
    }

    public Project(String name, String description, String stack, User owner) {
        this.name = name;
        this.description = description;
        this.stack = stack;
        this.owner = owner;
        this.createdAt = LocalDateTime.now();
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

    public User getOwner() {
        return owner;
    }

    public void update(String name, String description, String stack) {
        this.name = name;
        this.description = description;
        this.stack = stack;
    }
}
