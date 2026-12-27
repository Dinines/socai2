//
// Created by lychee on 24-5-12.
//

#ifndef BGW_SVC_RUN_ONLY_ONE_H
#define BGW_SVC_RUN_ONLY_ONE_H

#include <sys/stat.h>
#include <fcntl.h>

#define BUF_SIZE 100            /* Large enough to hold maximum PID as string */

#include <stdio.h>      /* Standard I/O functions */
#include <stdlib.h>     /* Prototypes of commonly used library functions,
                           plus EXIT_SUCCESS and EXIT_FAILURE constants */
#include <unistd.h>     /* Prototypes for many system calls */

#include <errno.h>
#include <string.h>
#include <iostream>
#include "spdlogheader.h"

static int
lockReg(int fd, int cmd, int type, int whence, int start, off_t len) {
    struct flock fl;

    fl.l_type = type;
    fl.l_whence = whence;
    fl.l_start = start;
    fl.l_len = len;

    return fcntl(fd, cmd, &fl);
}

int                     /* Lock a file region using nonblocking F_SETLK */
lockRegion(int fd, int type, int whence, int start, int len) {
    return lockReg(fd, F_SETLK, type, whence, start, len);
}

pid_t
regionIsLocked(int fd, int type, int whence, int start, int len) {
    struct flock fl;

    fl.l_type = type;
    fl.l_whence = whence;
    fl.l_start = start;
    fl.l_len = len;

    if (fcntl(fd, F_GETLK, &fl) == -1)
        return -1;

    return (fl.l_type == F_UNLCK) ? 0 : fl.l_pid;
}


#define CPF_CLOEXEC 1

int
createPidFile(const char *progName, const char *pidFile, int flags) {



    int fd;
    char buf[BUF_SIZE];

    fd = open(pidFile, O_RDWR | O_CREAT, S_IRUSR | S_IWUSR);
    if (fd == -1) {
        logger_daily_console->error("cannot open pid file {}", pidFile);
        exit(1);
    }
//    errExit("Could not open PID file %s", pidFile);

    if (flags & CPF_CLOEXEC) {


        flags = fcntl(fd, F_GETFD);                     /* Fetch flags */
        if (flags == -1) {
            logger_daily_console->error("cannot get flags for pid file {}", pidFile);
            exit(1);
        }
//errExit
        flags |= FD_CLOEXEC;                            /* Turn on FD_CLOEXEC */

        if (fcntl(fd, F_SETFD, flags) == -1)  {
            logger_daily_console->error("cannot set flags for pid file {}", pidFile);
            exit(1);
        }          /* Update flags */


    }

    if (lockRegion(fd, F_WRLCK, SEEK_SET, 0, 0) == -1) {
        if (errno == EAGAIN || errno == EACCES) {


            logger_daily_console->error("PID file {} is locked; probably {} is already running", pidFile, progName);

            exit(1);
        } else {
            logger_daily_console->error("Unable to lock PID file {} ", progName);

            exit(1);
        }
    }

    if (ftruncate(fd, 0) == -1) {
        logger_daily_console->error("Unable to truncate PID file {} ", pidFile);

        exit(1);
    }

    snprintf(buf, BUF_SIZE, "%ld\n", (long) getpid());
    if (write(fd, buf, strlen(buf)) != strlen(buf)) {
        logger_daily_console->error("Unable to truncate PID file {} ", pidFile);
        exit(1);
    }


    logger_daily_console->info("get pid success : {} {} ", pidFile, (long) getpid());//fatal

    return fd;

}
//int main(){
//    std::cout<<"hello world"<<std::endl;
//    std::string pid_file{"./bgw_daemon.pid"};
//    std::string prog_name = "bgw_daemon";
//
//    createPidFile(prog_name.c_str(), pid_file.c_str(),1);
//    std::cout<<"hsa"<<std::endl;
//    sleep(30);
//    return 0;
//}

#endif //BGW_SVC_RUN_ONLY_ONE_H
